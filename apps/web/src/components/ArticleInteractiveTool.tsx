"use client";

import type { ReactNode } from "react";
import { useState } from "react";
import {
  Calculator,
  CarFront,
  ClipboardCheck,
  Copy,
  Mail,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { getArticleToolSummary } from "@/lib/article-tools";

type ArticleInteractiveToolProps = {
  slug: string;
};

type CheckState = "pass" | "concern" | "unknown";

type InspectionItem = {
  id: string;
  critical?: boolean;
  label: string;
  detail: string;
};

const inspectionItems: InspectionItem[] = [
  {
    id: "vin_shared",
    critical: true,
    label: "VIN and title details were shared before the visit",
    detail: "No VIN, no real homework.",
  },
  {
    id: "title_clear",
    critical: true,
    label: "Title status and seller identity line up cleanly",
    detail: "A title mismatch is a pause, not a detail.",
  },
  {
    id: "history_checked",
    label: "History report and recall check are done",
    detail: "You want the paper story before the parking-lot story.",
  },
  {
    id: "condition_consistent",
    label: "Exterior, tires, and interior wear match the vehicle story",
    detail: "Condition should make sense relative to mileage and price.",
  },
  {
    id: "test_drive_clean",
    label: "Cold start and test drive felt normal",
    detail: "No major vibration, warning lights, or obvious braking/steering surprises.",
  },
  {
    id: "ppi_allowed",
    critical: true,
    label: "Seller allows an independent pre-purchase inspection",
    detail: "Resistance here is one of the clearest used-car red flags.",
  },
  {
    id: "price_clear",
    critical: true,
    label: "Full price and fees are in writing",
    detail: "A used-car deal still needs clear money math.",
  },
  {
    id: "deposit_clear",
    critical: true,
    label: "Deposit terms are clear and refundable if conditions fail",
    detail: "No deposit should outrun inspection or paperwork clarity.",
  },
];

const checkStateOptions: Array<{ label: string; value: CheckState }> = [
  { label: "Looks good", value: "pass" },
  { label: "Concern", value: "concern" },
  { label: "Still unknown", value: "unknown" },
];

const sharedInputClassName =
  "w-full rounded-[1rem] border border-[var(--border-soft)] bg-white px-3 py-2.5 text-sm text-[var(--brand-navy)] transition focus:border-[rgba(18,181,203,0.45)] focus:outline-none focus:ring-2 focus:ring-[rgba(18,181,203,0.14)]";

const sharedTextareaClassName = `${sharedInputClassName} min-h-[13rem] resize-y leading-7`;

const sharedCheckboxClassName =
  "h-4 w-4 rounded border-[var(--border-soft)] text-[var(--brand-teal)] focus:ring-[rgba(18,181,203,0.2)]";

export default function ArticleInteractiveTool({ slug }: ArticleInteractiveToolProps) {
  const tool = getArticleToolSummary(slug);

  if (!tool) {
    return null;
  }

  return (
    <section
      id="article-tool"
      className="rounded-[1.6rem] border border-[rgba(18,181,203,0.22)] bg-[linear-gradient(180deg,rgba(237,250,252,0.95),rgba(255,255,255,0.98))] p-5 shadow-[0_22px_52px_rgba(15,23,42,0.06)] sm:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-3">
          <div className="inline-flex items-center gap-2 rounded-full border border-[rgba(18,181,203,0.2)] bg-white px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            <Sparkles className="h-3.5 w-3.5" />
            {tool.badge}
          </div>
          <div>
            <h2 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-3xl">
              {tool.title}
            </h2>
            <p className="mt-3 max-w-3xl text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
              {tool.teaser}
            </p>
          </div>
        </div>
      </div>

      <div className="mt-6">
        {tool.kind === "email_builder" ? <OtdEmailBuilder /> : null}
        {tool.kind === "finance_checker" ? <FinanceOfficeDealChecker /> : null}
        {tool.kind === "inspection_checklist" ? <UsedCarInspectionScorecard /> : null}
        {tool.kind === "budget_planner" ? <FirstTimeBuyerBudgetPlanner /> : null}
        {tool.kind === "ownership_comparator" ? <NewVsUsedComparator /> : null}
      </div>
    </section>
  );
}

function OtdEmailBuilder() {
  const [year, setYear] = useState("2026");
  const [make, setMake] = useState("Lexus");
  const [model, setModel] = useState("LX 600");
  const [trim, setTrim] = useState("Luxury");
  const [zipCode, setZipCode] = useState("");
  const [stockNumber, setStockNumber] = useState("");
  const [vin, setVin] = useState("");
  const [openToSimilar, setOpenToSimilar] = useState(true);
  const [compareFinancingLater, setCompareFinancingLater] = useState(true);
  const [buyerName, setBuyerName] = useState("");
  const [copyState, setCopyState] = useState<"idle" | "copied">("idle");

  const vehicleLabel = [year, make, model, trim].filter(Boolean).join(" ").trim() || "the vehicle";
  const hasSpecificUnit = Boolean(stockNumber.trim() || vin.trim());
  const subject = hasSpecificUnit
    ? `OTD price request for ${stockNumber.trim() ? `stock #${stockNumber.trim()}` : `VIN ${vin.trim()}`}`
    : "Request for written out-the-door price";
  const bodyLines = [
    "Hi,",
    "",
    hasSpecificUnit
      ? `Please send your written out-the-door breakdown for ${vehicleLabel}${stockNumber.trim() ? `, stock #${stockNumber.trim()}` : ""}${vin.trim() ? `${stockNumber.trim() ? " / " : ", "}VIN ${vin.trim()}` : ""}.`
      : `I am comparing offers on ${vehicleLabel}. If this vehicle is still available, please send your written out-the-door breakdown including:`,
    hasSpecificUnit ? "" : "- selling price",
    hasSpecificUnit ? "" : "- dealer documentation or processing fee",
    hasSpecificUnit ? "" : "- dealer-installed products or accessories already included",
    hasSpecificUnit && zipCode.trim()
      ? `Please include taxes based on ZIP code ${zipCode.trim()}, title, registration, dealer fee, dealer-installed products, and the final OTD in one email.`
      : "",
    !hasSpecificUnit && zipCode.trim() ? `- taxes based on ZIP code ${zipCode.trim()}` : "",
    !hasSpecificUnit ? "- title and registration fees" : "",
    !hasSpecificUnit ? "- total out-the-door price" : "",
    !hasSpecificUnit ? "- VIN or stock number" : "",
    "",
    "If there are any required accessories, protection products, or packages already on the vehicle, please list them separately.",
    openToSimilar
      ? "If this exact unit is unavailable, feel free to include a similar in-stock vehicle with the same trim and any major package differences called out clearly."
      : "",
    compareFinancingLater ? "I am comparing total purchase price first and will review financing separately." : "",
    "",
    "Email is best for me while I compare options. Thank you.",
    buyerName.trim() ? "" : "",
    buyerName.trim() ? buyerName.trim() : "",
  ].filter(Boolean);
  const generatedMessage = `Subject: ${subject}\n\n${bodyLines.join("\n")}`;

  return (
    <div className="grid gap-5 xl:grid-cols-[0.94fr_1.06fr]">
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Year">
            <input className={sharedInputClassName} value={year} onChange={(event) => setYear(event.target.value)} />
          </Field>
          <Field label="Make">
            <input className={sharedInputClassName} value={make} onChange={(event) => setMake(event.target.value)} />
          </Field>
          <Field label="Model">
            <input className={sharedInputClassName} value={model} onChange={(event) => setModel(event.target.value)} />
          </Field>
          <Field label="Trim">
            <input className={sharedInputClassName} value={trim} onChange={(event) => setTrim(event.target.value)} />
          </Field>
          <Field label="ZIP code">
            <input
              className={sharedInputClassName}
              inputMode="numeric"
              placeholder="75225"
              value={zipCode}
              onChange={(event) => setZipCode(event.target.value)}
            />
          </Field>
          <Field label="Buyer name (optional)">
            <input
              className={sharedInputClassName}
              placeholder="Tina Whatley"
              value={buyerName}
              onChange={(event) => setBuyerName(event.target.value)}
            />
          </Field>
          <Field label="Stock number (optional)">
            <input
              className={sharedInputClassName}
              placeholder="L12345"
              value={stockNumber}
              onChange={(event) => setStockNumber(event.target.value)}
            />
          </Field>
          <Field label="VIN (optional)">
            <input
              className={sharedInputClassName}
              placeholder="JTJ..."
              value={vin}
              onChange={(event) => setVin(event.target.value)}
            />
          </Field>
        </div>

        <div className="grid gap-3">
          <CheckboxField
            checked={openToSimilar}
            label="Allow similar in-stock alternatives if the exact unit is gone"
            onChange={setOpenToSimilar}
          />
          <CheckboxField
            checked={compareFinancingLater}
            label="Include the line that keeps the conversation out of monthly payment talk"
            onChange={setCompareFinancingLater}
          />
        </div>
      </div>

      <ToolOutput
        icon={<Mail className="h-5 w-5" />}
        title="Copy-ready email"
        subtitle="This version asks for the OTD breakdown, separates dealer add-ons, and keeps financing in the right lane."
        actionLabel={copyState === "copied" ? "Copied" : "Copy email"}
        onAction={async () => {
          const copied = await safeCopy(generatedMessage);
          if (!copied) {
            return;
          }
          setCopyState("copied");
          window.setTimeout(() => setCopyState("idle"), 1400);
        }}
      >
        <textarea className={sharedTextareaClassName} readOnly value={generatedMessage} />
      </ToolOutput>
    </div>
  );
}

function FinanceOfficeDealChecker() {
  const [amountFinanced, setAmountFinanced] = useState("53120");
  const [apr, setApr] = useState("7.4");
  const [termMonths, setTermMonths] = useState("72");
  const [benchmarkApr, setBenchmarkApr] = useState("5.9");
  const [optionalProductsTotal, setOptionalProductsTotal] = useState("2895");
  const [comparisonTerm, setComparisonTerm] = useState("60");

  const principal = parseNumber(amountFinanced);
  const aprValue = parseNumber(apr);
  const benchmarkAprValue = parseNumber(benchmarkApr);
  const termValue = clampWholeNumber(termMonths);
  const comparisonTermValue = clampWholeNumber(comparisonTerm);
  const optionalProductsValue = parseNumber(optionalProductsTotal);
  const payment = computeMonthlyPayment(principal, aprValue, termValue);
  const totalOfPayments = payment * termValue;
  const financeCharge = totalOfPayments - principal;
  const benchmarkPayment = computeMonthlyPayment(principal, benchmarkAprValue, termValue);
  const benchmarkTotal = benchmarkPayment * termValue;
  const markupCost = totalOfPayments - benchmarkTotal;
  const strippedPrincipal = Math.max(principal - optionalProductsValue, 0);
  const paymentWithoutProducts = computeMonthlyPayment(strippedPrincipal, aprValue, termValue);
  const productPaymentImpact = payment - paymentWithoutProducts;
  const comparisonPayment = computeMonthlyPayment(principal, aprValue, comparisonTermValue);
  const comparisonTotal = comparisonPayment * comparisonTermValue;
  const comparisonInterest = comparisonTotal - principal;

  const warnings: string[] = [];
  if (termValue >= 84) {
    warnings.push("The term is very long. A lower payment here may just mean you are stretching the contract.");
  }
  if (optionalProductsValue >= 1500) {
    warnings.push("The optional-product stack is large enough that you should insist on a no-products version first.");
  }
  if (aprValue - benchmarkAprValue >= 1) {
    warnings.push("The gap versus your benchmark APR is meaningful enough to ask whether this is the lowest approved rate.");
  }
  if (productPaymentImpact >= 35) {
    warnings.push("The optional products are materially changing the monthly payment, not just the paperwork.");
  }

  return (
    <div className="grid gap-5 xl:grid-cols-[0.92fr_1.08fr]">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Amount financed">
          <MoneyInput value={amountFinanced} onChange={setAmountFinanced} />
        </Field>
        <Field label="APR">
          <NumberInput suffix="%" value={apr} onChange={setApr} />
        </Field>
        <Field label="Loan term">
          <NumberInput suffix="months" value={termMonths} onChange={setTermMonths} />
        </Field>
        <Field label="Outside-bank or CU benchmark APR">
          <NumberInput suffix="%" value={benchmarkApr} onChange={setBenchmarkApr} />
        </Field>
        <Field label="Optional products total">
          <MoneyInput value={optionalProductsTotal} onChange={setOptionalProductsTotal} />
        </Field>
        <Field label="Comparison term">
          <NumberInput suffix="months" value={comparisonTerm} onChange={setComparisonTerm} />
        </Field>
      </div>

      <div className="space-y-4">
        <MetricGrid
          metrics={[
            { label: "Monthly payment", value: formatCurrency(payment) },
            { label: "Total of payments", value: formatCurrency(totalOfPayments) },
            { label: "Total interest", value: formatCurrency(financeCharge) },
            { label: "Rate-markup drag", value: formatCurrency(markupCost) },
            { label: "Payment from extras", value: formatCurrency(productPaymentImpact) },
            {
              label: `${comparisonTermValue}-month payment`,
              value: formatCurrency(comparisonPayment),
            },
          ]}
        />

        <InsightPanel
          icon={<Calculator className="h-5 w-5" />}
          title="What to ask for next"
          body={[
            `Ask to see the same deal with no optional products. That changes the payment by about ${formatCurrency(productPaymentImpact)} per month.`,
            `Ask whether ${formatPercent(aprValue)} is the lowest approved rate. Against your benchmark, the current structure adds about ${formatCurrency(markupCost)} over the term.`,
            `${comparisonTermValue} months raises the payment to about ${formatCurrency(comparisonPayment)}, but cuts total interest by roughly ${formatCurrency(financeCharge - comparisonInterest)}.`,
          ]}
          tone="default"
        />

        {warnings.length > 0 ? (
          <InsightPanel
            icon={<ShieldAlert className="h-5 w-5" />}
            title="Red flags worth slowing down for"
            body={warnings}
            tone="warning"
          />
        ) : null}
      </div>
    </div>
  );
}

function UsedCarInspectionScorecard() {
  const [checks, setChecks] = useState<Record<string, CheckState>>({
    vin_shared: "unknown",
    title_clear: "unknown",
    history_checked: "unknown",
    condition_consistent: "unknown",
    test_drive_clean: "unknown",
    ppi_allowed: "unknown",
    price_clear: "unknown",
    deposit_clear: "unknown",
  });

  const passCount = inspectionItems.filter((item) => checks[item.id] === "pass").length;
  const concernItems = inspectionItems.filter((item) => checks[item.id] === "concern");
  const unknownItems = inspectionItems.filter((item) => checks[item.id] === "unknown");
  const criticalConcern = concernItems.find((item) => item.critical);

  let verdictTitle = "Do not leave a deposit yet";
  let verdictTone: "default" | "warning" = "warning";
  let verdictBody = "There are still too many unknowns to treat this used-car deal as ready.";

  if (criticalConcern) {
    verdictTitle = "Pause or walk away";
    verdictBody = `${criticalConcern.label} is a core blocker. Resolve that before you spend more time or money on the car.`;
  } else if (concernItems.length === 0 && unknownItems.length <= 1 && passCount >= 7) {
    verdictTitle = "Proceed, but keep the PPI and paperwork discipline";
    verdictTone = "default";
    verdictBody = "The deal looks organized enough to keep moving, assuming the inspection and final paperwork still hold up.";
  } else if (concernItems.length <= 1 && unknownItems.length <= 3) {
    verdictTitle = "Proceed only if the next step closes the gaps";
    verdictBody = "You are close, but one more loose thread can still become a bad deposit decision.";
  }

  const nextSteps = [
    criticalConcern ? `Resolve: ${criticalConcern.label}.` : null,
    unknownItems.length > 0
      ? `Close the remaining unknowns: ${unknownItems
          .slice(0, 3)
          .map((item) => item.label.toLowerCase())
          .join("; ")}.`
      : null,
    checks.ppi_allowed !== "pass"
      ? "Do not move money until the seller clearly allows an independent pre-purchase inspection."
      : "Keep the independent inspection in front of any deposit or rushed commitment.",
  ].filter(Boolean) as string[];

  return (
    <div className="grid gap-5 xl:grid-cols-[0.98fr_1.02fr]">
      <div className="space-y-3">
        {inspectionItems.map((item) => (
          <div
            key={item.id}
            className="rounded-[1rem] border border-[var(--border-soft)] bg-white px-4 py-4"
          >
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">{item.detail}</p>
              </div>
              <select
                className={`${sharedInputClassName} w-full sm:w-40`}
                value={checks[item.id]}
                onChange={(event) =>
                  setChecks((current) => ({
                    ...current,
                    [item.id]: event.target.value as CheckState,
                  }))
                }
              >
                {checkStateOptions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        ))}
      </div>

      <div className="space-y-4">
        <MetricGrid
          metrics={[
            { label: "Checks passed", value: String(passCount) },
            { label: "Concerns", value: String(concernItems.length) },
            { label: "Still unknown", value: String(unknownItems.length) },
          ]}
        />

        <InsightPanel
          icon={<ClipboardCheck className="h-5 w-5" />}
          title={verdictTitle}
          body={[verdictBody, ...nextSteps]}
          tone={verdictTone}
        />

        {concernItems.length > 0 ? (
          <InsightPanel
            icon={<ShieldAlert className="h-5 w-5" />}
            title="Specific concerns"
            body={concernItems.map((item) => item.label)}
            tone="warning"
          />
        ) : null}
      </div>
    </div>
  );
}

function FirstTimeBuyerBudgetPlanner() {
  const [monthlyBudget, setMonthlyBudget] = useState("925");
  const [insurance, setInsurance] = useState("225");
  const [fuelOrCharging, setFuelOrCharging] = useState("165");
  const [maintenanceReserve, setMaintenanceReserve] = useState("80");
  const [downPayment, setDownPayment] = useState("4000");
  const [apr, setApr] = useState("6.5");
  const [termMonths, setTermMonths] = useState("60");
  const [taxesAndFees, setTaxesAndFees] = useState("2800");

  const monthlyBudgetValue = parseNumber(monthlyBudget);
  const insuranceValue = parseNumber(insurance);
  const fuelOrChargingValue = parseNumber(fuelOrCharging);
  const maintenanceReserveValue = parseNumber(maintenanceReserve);
  const downPaymentValue = parseNumber(downPayment);
  const aprValue = parseNumber(apr);
  const termValue = clampWholeNumber(termMonths);
  const taxesAndFeesValue = parseNumber(taxesAndFees);

  const maxMonthlyPayment = Math.max(
    monthlyBudgetValue - insuranceValue - fuelOrChargingValue - maintenanceReserveValue,
    0,
  );
  const maxAmountFinanced = inverseMonthlyPayment(maxMonthlyPayment, aprValue, termValue);
  const roughOtdCeiling = maxAmountFinanced + downPaymentValue;
  const roughVehiclePriceCeiling = Math.max(roughOtdCeiling - taxesAndFeesValue, 0);
  const warnings: string[] = [];
  if (maxMonthlyPayment <= 0) {
    warnings.push("Your other transportation costs already eat the full monthly budget. The payment target needs to come down or the budget needs to move up.");
  }
  if (termValue >= 72) {
    warnings.push("A long loan can make the payment look comfortable while the total deal gets more expensive.");
  }
  if (roughVehiclePriceCeiling < 15000) {
    warnings.push("Your rough vehicle-price ceiling is tight enough that insurance and maintenance assumptions matter a lot.");
  }

  return (
    <div className="grid gap-5 xl:grid-cols-[0.92fr_1.08fr]">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Monthly transportation budget">
          <MoneyInput value={monthlyBudget} onChange={setMonthlyBudget} />
        </Field>
        <Field label="Insurance per month">
          <MoneyInput value={insurance} onChange={setInsurance} />
        </Field>
        <Field label="Fuel or charging per month">
          <MoneyInput value={fuelOrCharging} onChange={setFuelOrCharging} />
        </Field>
        <Field label="Maintenance reserve per month">
          <MoneyInput value={maintenanceReserve} onChange={setMaintenanceReserve} />
        </Field>
        <Field label="Down payment">
          <MoneyInput value={downPayment} onChange={setDownPayment} />
        </Field>
        <Field label="APR">
          <NumberInput suffix="%" value={apr} onChange={setApr} />
        </Field>
        <Field label="Loan term">
          <NumberInput suffix="months" value={termMonths} onChange={setTermMonths} />
        </Field>
        <Field label="Estimated taxes and fees">
          <MoneyInput value={taxesAndFees} onChange={setTaxesAndFees} />
        </Field>
      </div>

      <div className="space-y-4">
        <MetricGrid
          metrics={[
            { label: "Room for payment", value: formatCurrency(maxMonthlyPayment) },
            { label: "Max amount financed", value: formatCurrency(maxAmountFinanced) },
            { label: "Rough OTD ceiling", value: formatCurrency(roughOtdCeiling) },
            { label: "Vehicle price ceiling", value: formatCurrency(roughVehiclePriceCeiling) },
          ]}
        />

        <InsightPanel
          icon={<CarFront className="h-5 w-5" />}
          title="How to use this number"
          body={[
            `If you hold the monthly transportation budget at ${formatCurrency(monthlyBudgetValue)}, the car payment itself wants to stay around ${formatCurrency(maxMonthlyPayment)}.`,
            `That roughly supports ${formatCurrency(maxAmountFinanced)} financed over ${termValue} months at ${formatPercent(aprValue)} APR.`,
            `With ${formatCurrency(downPaymentValue)} down and about ${formatCurrency(taxesAndFeesValue)} reserved for taxes and fees, a realistic vehicle-price ceiling is around ${formatCurrency(roughVehiclePriceCeiling)}.`,
          ]}
          tone="default"
        />

        {warnings.length > 0 ? (
          <InsightPanel
            icon={<ShieldAlert className="h-5 w-5" />}
            title="Budget cautions"
            body={warnings}
            tone="warning"
          />
        ) : null}
      </div>
    </div>
  );
}

function NewVsUsedComparator() {
  const [ownershipYears, setOwnershipYears] = useState("5");
  const [riskTolerance, setRiskTolerance] = useState<"low" | "medium" | "high">("medium");

  const [newOtd, setNewOtd] = useState("62150");
  const [newDownPayment, setNewDownPayment] = useState("5000");
  const [newApr, setNewApr] = useState("5.9");
  const [newTerm, setNewTerm] = useState("60");
  const [newInsurance, setNewInsurance] = useState("230");
  const [newMaintenance, setNewMaintenance] = useState("55");
  const [newResale, setNewResale] = useState("36500");

  const [usedOtd, setUsedOtd] = useState("52400");
  const [usedDownPayment, setUsedDownPayment] = useState("5000");
  const [usedApr, setUsedApr] = useState("7.4");
  const [usedTerm, setUsedTerm] = useState("60");
  const [usedInsurance, setUsedInsurance] = useState("205");
  const [usedMaintenance, setUsedMaintenance] = useState("135");
  const [usedResale, setUsedResale] = useState("25500");

  const months = Math.max(clampWholeNumber(ownershipYears) * 12, 12);
  const newScenario = buildOwnershipScenario({
    downPayment: parseNumber(newDownPayment),
    insurance: parseNumber(newInsurance),
    maintenance: parseNumber(newMaintenance),
    otd: parseNumber(newOtd),
    apr: parseNumber(newApr),
    resale: parseNumber(newResale),
    termMonths: clampWholeNumber(newTerm),
    ownershipMonths: months,
  });
  const usedScenario = buildOwnershipScenario({
    downPayment: parseNumber(usedDownPayment),
    insurance: parseNumber(usedInsurance),
    maintenance: parseNumber(usedMaintenance),
    otd: parseNumber(usedOtd),
    apr: parseNumber(usedApr),
    resale: parseNumber(usedResale),
    termMonths: clampWholeNumber(usedTerm),
    ownershipMonths: months,
  });

  const monthlyGap = newScenario.monthlyOwnershipCost - usedScenario.monthlyOwnershipCost;
  const closeEnoughForNew =
    newScenario.monthlyOwnershipCost <= usedScenario.monthlyOwnershipCost * 1.12;

  let recommendationTitle = "Used has the cleaner cost edge";
  let recommendationBody =
    "On these assumptions, used is keeping more money in the buyer's pocket over the planned ownership window.";

  if (riskTolerance === "low" && closeEnoughForNew) {
    recommendationTitle = "New deserves the calmer-process nod";
    recommendationBody =
      "The cost gap is not wide enough to overwhelm the warranty and lower-maintenance comfort that usually comes with new.";
  } else if (monthlyGap <= 0) {
    recommendationTitle = "New is carrying the better total picture";
    recommendationBody =
      "The financing, recurring cost, and resale assumptions are good enough here that new is not just the higher-sticker option.";
  } else if (Math.abs(monthlyGap) < 75) {
    recommendationTitle = "The answer is close enough that risk tolerance should decide it";
    recommendationBody =
      "The cost gap is tight. Warranty comfort, inspection confidence, and your appetite for repair surprises should carry more weight than a small monthly difference.";
  }

  return (
    <div className="space-y-5">
      <div className="grid gap-4 rounded-[1.2rem] border border-[var(--border-soft)] bg-white px-4 py-4 lg:grid-cols-[repeat(2,minmax(0,1fr))_15rem]">
        <Field label="Ownership window">
          <NumberInput suffix="years" value={ownershipYears} onChange={setOwnershipYears} />
        </Field>
        <Field label="Repair-shock tolerance">
          <select
            className={sharedInputClassName}
            value={riskTolerance}
            onChange={(event) => setRiskTolerance(event.target.value as "low" | "medium" | "high")}
          >
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
        </Field>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <ScenarioCard
          title="New vehicle"
          fields={[
            { label: "OTD", value: newOtd, onChange: setNewOtd, kind: "money" },
            { label: "Down payment", value: newDownPayment, onChange: setNewDownPayment, kind: "money" },
            { label: "APR", value: newApr, onChange: setNewApr, kind: "percent" },
            { label: "Term", value: newTerm, onChange: setNewTerm, kind: "months" },
            { label: "Insurance / month", value: newInsurance, onChange: setNewInsurance, kind: "money" },
            { label: "Maintenance / month", value: newMaintenance, onChange: setNewMaintenance, kind: "money" },
            { label: "Expected resale", value: newResale, onChange: setNewResale, kind: "money" },
          ]}
          scenario={newScenario}
        />
        <ScenarioCard
          title="Used vehicle"
          fields={[
            { label: "OTD", value: usedOtd, onChange: setUsedOtd, kind: "money" },
            { label: "Down payment", value: usedDownPayment, onChange: setUsedDownPayment, kind: "money" },
            { label: "APR", value: usedApr, onChange: setUsedApr, kind: "percent" },
            { label: "Term", value: usedTerm, onChange: setUsedTerm, kind: "months" },
            { label: "Insurance / month", value: usedInsurance, onChange: setUsedInsurance, kind: "money" },
            { label: "Maintenance / month", value: usedMaintenance, onChange: setUsedMaintenance, kind: "money" },
            { label: "Expected resale", value: usedResale, onChange: setUsedResale, kind: "money" },
          ]}
          scenario={usedScenario}
        />
      </div>

      <InsightPanel
        icon={<Calculator className="h-5 w-5" />}
        title={recommendationTitle}
        body={[
          recommendationBody,
          `Estimated monthly ownership cost: new ${formatCurrency(newScenario.monthlyOwnershipCost)} vs used ${formatCurrency(usedScenario.monthlyOwnershipCost)}.`,
          `Net ownership cost over ${months / 12} years: new ${formatCurrency(newScenario.netOwnershipCost)} vs used ${formatCurrency(usedScenario.netOwnershipCost)}.`,
        ]}
        tone="default"
      />
    </div>
  );
}

function ScenarioCard({
  title,
  fields,
  scenario,
}: {
  title: string;
  fields: Array<{
    label: string;
    value: string;
    onChange: (value: string) => void;
    kind: "money" | "percent" | "months";
  }>;
  scenario: OwnershipScenario;
}) {
  return (
    <div className="rounded-[1.2rem] border border-[var(--border-soft)] bg-white px-4 py-4">
      <div className="mb-4">
        <p className="text-lg font-semibold text-[var(--brand-navy)]">{title}</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {fields.map((field) => (
          <Field key={field.label} label={field.label}>
            {field.kind === "money" ? (
              <MoneyInput value={field.value} onChange={field.onChange} />
            ) : (
              <NumberInput
                value={field.value}
                onChange={field.onChange}
                suffix={field.kind === "percent" ? "%" : "months"}
              />
            )}
          </Field>
        ))}
      </div>

      <div className="mt-5 grid gap-3 sm:grid-cols-2">
        <MiniMetric label="Monthly payment" value={formatCurrency(scenario.payment)} />
        <MiniMetric label="Monthly ownership cost" value={formatCurrency(scenario.monthlyOwnershipCost)} />
        <MiniMetric label="Remaining balance" value={formatCurrency(scenario.remainingBalance)} />
        <MiniMetric label="Net ownership cost" value={formatCurrency(scenario.netOwnershipCost)} />
      </div>
    </div>
  );
}

type OwnershipScenario = {
  monthlyOwnershipCost: number;
  netOwnershipCost: number;
  payment: number;
  remainingBalance: number;
};

function buildOwnershipScenario({
  downPayment,
  insurance,
  maintenance,
  otd,
  apr,
  resale,
  termMonths,
  ownershipMonths,
}: {
  downPayment: number;
  insurance: number;
  maintenance: number;
  otd: number;
  apr: number;
  resale: number;
  termMonths: number;
  ownershipMonths: number;
}): OwnershipScenario {
  const principal = Math.max(otd - downPayment, 0);
  const payment = computeMonthlyPayment(principal, apr, termMonths);
  const monthsPaid = Math.min(termMonths, ownershipMonths);
  const paidDuringHorizon = payment * monthsPaid;
  const remainingBalance = computeRemainingBalance(principal, apr, termMonths, monthsPaid);
  const recurringCost = (insurance + maintenance) * ownershipMonths;
  const saleCash = resale - remainingBalance;
  const netOwnershipCost = downPayment + paidDuringHorizon + recurringCost - saleCash;

  return {
    monthlyOwnershipCost: ownershipMonths > 0 ? netOwnershipCost / ownershipMonths : 0,
    netOwnershipCost,
    payment,
    remainingBalance,
  };
}

function ToolOutput({
  actionLabel,
  children,
  icon,
  onAction,
  subtitle,
  title,
}: {
  actionLabel: string;
  children: ReactNode;
  icon: ReactNode;
  onAction: () => void | Promise<void>;
  subtitle: string;
  title: string;
}) {
  return (
    <div className="rounded-[1.2rem] border border-[var(--border-soft)] bg-white px-4 py-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)]">
            {icon}
            {title}
          </div>
          <p className="mt-2 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">{subtitle}</p>
        </div>
        <button
          type="button"
          onClick={onAction}
          className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
        >
          <Copy className="h-4 w-4" />
          {actionLabel}
        </button>
      </div>
      <div className="mt-4">{children}</div>
    </div>
  );
}

function MetricGrid({
  metrics,
}: {
  metrics: Array<{ label: string; value: string }>;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {metrics.map((metric) => (
        <MiniMetric key={metric.label} label={metric.label} value={metric.value} />
      ))}
    </div>
  );
}

function MiniMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[1rem] border border-[var(--border-soft)] bg-white px-4 py-3">
      <p className="text-[0.72rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className="mt-2 text-xl font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function InsightPanel({
  body,
  icon,
  title,
  tone,
}: {
  body: string[];
  icon: ReactNode;
  title: string;
  tone: "default" | "warning";
}) {
  return (
    <div
      className={`rounded-[1.2rem] border px-4 py-4 ${
        tone === "warning"
          ? "border-[rgba(245,158,11,0.24)] bg-[rgba(255,247,237,0.9)]"
          : "border-[var(--border-soft)] bg-white"
      }`}
    >
      <div className="inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)]">
        {icon}
        {title}
      </div>
      <div className="mt-3 space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
        {body.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
    </div>
  );
}

function Field({ children, label }: { children: ReactNode; label: string }) {
  return (
    <label className="block space-y-2">
      <span className="text-sm font-medium text-[var(--brand-navy)]">{label}</span>
      {children}
    </label>
  );
}

function CheckboxField({
  checked,
  label,
  onChange,
}: {
  checked: boolean;
  label: string;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex items-start gap-3 rounded-[1rem] border border-[var(--border-soft)] bg-white px-4 py-3 text-sm leading-7 text-[var(--brand-slate)]">
      <input
        checked={checked}
        className={sharedCheckboxClassName}
        type="checkbox"
        onChange={(event) => onChange(event.target.checked)}
      />
      <span>{label}</span>
    </label>
  );
}

function MoneyInput({
  onChange,
  value,
}: {
  onChange: (value: string) => void;
  value: string;
}) {
  return (
    <div className="relative">
      <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm text-[var(--brand-slate)]">
        $
      </span>
      <input
        className={`${sharedInputClassName} pl-7`}
        inputMode="decimal"
        value={value}
        onChange={(event) => onChange(stripNumberInput(event.target.value))}
      />
    </div>
  );
}

function NumberInput({
  onChange,
  suffix,
  value,
}: {
  onChange: (value: string) => void;
  suffix?: string;
  value: string;
}) {
  return (
    <div className="relative">
      <input
        className={`${sharedInputClassName} ${suffix ? "pr-18" : ""}`}
        inputMode="decimal"
        value={value}
        onChange={(event) => onChange(stripNumberInput(event.target.value))}
      />
      {suffix ? (
        <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
          {suffix}
        </span>
      ) : null}
    </div>
  );
}

function stripNumberInput(value: string) {
  return value.replace(/[^0-9.-]/g, "");
}

function parseNumber(value: string) {
  if (!value.trim()) {
    return 0;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function clampWholeNumber(value: string) {
  return Math.max(Math.round(parseNumber(value)), 0);
}

function computeMonthlyPayment(principal: number, apr: number, termMonths: number) {
  if (principal <= 0 || termMonths <= 0) {
    return 0;
  }

  const monthlyRate = apr / 100 / 12;
  if (monthlyRate <= 0) {
    return principal / termMonths;
  }

  return (principal * monthlyRate) / (1 - Math.pow(1 + monthlyRate, -termMonths));
}

function inverseMonthlyPayment(payment: number, apr: number, termMonths: number) {
  if (payment <= 0 || termMonths <= 0) {
    return 0;
  }

  const monthlyRate = apr / 100 / 12;
  if (monthlyRate <= 0) {
    return payment * termMonths;
  }

  return payment * ((1 - Math.pow(1 + monthlyRate, -termMonths)) / monthlyRate);
}

function computeRemainingBalance(
  principal: number,
  apr: number,
  termMonths: number,
  monthsPaid: number,
) {
  if (principal <= 0 || termMonths <= 0 || monthsPaid >= termMonths) {
    return 0;
  }

  const monthlyRate = apr / 100 / 12;
  if (monthlyRate <= 0) {
    return Math.max(principal - (principal / termMonths) * monthsPaid, 0);
  }

  const payment = computeMonthlyPayment(principal, apr, termMonths);
  return (
    principal * Math.pow(1 + monthlyRate, monthsPaid) -
    payment * ((Math.pow(1 + monthlyRate, monthsPaid) - 1) / monthlyRate)
  );
}

function formatCurrency(value: number) {
  return `$${Math.round(value).toLocaleString()}`;
}

function formatPercent(value: number) {
  return `${value.toFixed(1)}%`;
}

async function safeCopy(value: string) {
  if (typeof navigator === "undefined" || !navigator.clipboard?.writeText) {
    return false;
  }
  try {
    await navigator.clipboard.writeText(value);
    return true;
  } catch {
    return false;
  }
}
