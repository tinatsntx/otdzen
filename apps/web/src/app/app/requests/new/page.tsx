"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, CarFront } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { VehicleCatalogOptionsResponse } from "@/lib/types";
import { US_STATE_OPTIONS } from "@/lib/us-states";

const DRIVETRAIN_OPTIONS = [
  { value: "", label: "Any / let the agent filter" },
  { value: "4WD", label: "4WD" },
  { value: "AWD", label: "AWD" },
  { value: "FWD", label: "FWD" },
  { value: "RWD", label: "RWD" },
];

async function fetchCatalogOptions(path: string): Promise<VehicleCatalogOptionsResponse> {
  const response = await fetch(getApiUrl(path), {
    method: "GET",
    cache: "no-store",
  });

  if (!response.ok) {
    throw new Error(`Catalog request failed with status ${response.status}`);
  }

  return (await response.json()) as VehicleCatalogOptionsResponse;
}

export default function NewRequestPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [catalogBootstrapping, setCatalogBootstrapping] = useState(true);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [trimsLoading, setTrimsLoading] = useState(false);
  const [yearOptions, setYearOptions] = useState<string[]>([]);
  const [makeOptions, setMakeOptions] = useState<string[]>([]);
  const [modelOptions, setModelOptions] = useState<string[]>([]);
  const [trimOptions, setTrimOptions] = useState<string[]>([]);
  const [trimSource, setTrimSource] = useState("manual_only");

  const [formData, setFormData] = useState({
    purchase_state: "",
    year_range: "",
    make: "",
    model: "",
    trim: "",
    drivetrain: "",
    msrp_cap: "",
    target_otd: "",
    finance_mode: "cash",
    radius_miles: "100",
    notes: "",
  });

  useEffect(() => {
    let cancelled = false;

    const loadCatalog = async () => {
      setCatalogBootstrapping(true);
      try {
        const [yearsResponse, makesResponse] = await Promise.all([
          fetchCatalogOptions("/api/vehicle-catalog/years"),
          fetchCatalogOptions("/api/vehicle-catalog/makes"),
        ]);
        if (cancelled) {
          return;
        }

        setYearOptions(yearsResponse.options);
        setMakeOptions(makesResponse.options);
        setCatalogError(null);
        setFormData((prev) => {
          if (prev.year_range) {
            return prev;
          }
          const currentYear = `${new Date().getFullYear()}`;
          return {
            ...prev,
            year_range: yearsResponse.options.includes(currentYear)
              ? currentYear
              : (yearsResponse.options[0] ?? ""),
          };
        });
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setCatalogError("The live catalog is temporarily unavailable. You can still enter vehicle details manually.");
        }
      } finally {
        if (!cancelled) {
          setCatalogBootstrapping(false);
        }
      }
    };

    void loadCatalog();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadBuyerSession = async () => {
      try {
        const response = await fetch("/api/buyer-session", {
          method: "GET",
          cache: "no-store",
        });
        if (!response.ok) {
          return;
        }

        const payload = (await response.json()) as {
          buyer?: {
            homeState?: string | null;
          } | null;
        };
        const homeState = payload.buyer?.homeState?.trim().toUpperCase() ?? "";
        if (!cancelled && homeState) {
          setFormData((prev) => (prev.purchase_state ? prev : { ...prev, purchase_state: homeState }));
        }
      } catch (error) {
        console.error(error);
      }
    };

    void loadBuyerSession();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    if (!formData.year_range || !formData.make) {
      setModelOptions([]);
      setModelsLoading(false);
      return () => {
        cancelled = true;
      };
    }

    const loadModels = async () => {
      setModelsLoading(true);
      setModelOptions([]);
      try {
        const response = await fetchCatalogOptions(
          `/api/vehicle-catalog/models?make=${encodeURIComponent(formData.make)}&year=${encodeURIComponent(formData.year_range)}`,
        );
        if (!cancelled) {
          setModelOptions(response.options);
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setModelOptions([]);
        }
      } finally {
        if (!cancelled) {
          setModelsLoading(false);
        }
      }
    };

    void loadModels();
    return () => {
      cancelled = true;
    };
  }, [formData.make, formData.year_range]);

  useEffect(() => {
    let cancelled = false;

    if (!formData.year_range || !formData.make || !formData.model) {
      setTrimOptions([]);
      setTrimSource("manual_only");
      setTrimsLoading(false);
      return () => {
        cancelled = true;
      };
    }

    const loadTrims = async () => {
      setTrimsLoading(true);
      setTrimOptions([]);
      try {
        const response = await fetchCatalogOptions(
          `/api/vehicle-catalog/trims?make=${encodeURIComponent(formData.make)}&model=${encodeURIComponent(formData.model)}&year=${encodeURIComponent(formData.year_range)}`,
        );
        if (!cancelled) {
          setTrimOptions(response.options);
          setTrimSource(response.source);
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setTrimOptions([]);
          setTrimSource("manual_only");
        }
      } finally {
        if (!cancelled) {
          setTrimsLoading(false);
        }
      }
    };

    void loadTrims();
    return () => {
      cancelled = true;
    };
  }, [formData.make, formData.model, formData.year_range]);

  const handleChange = (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    const { name, value } = event.target;
    setFormData((prev) => {
      if (name === "make") {
        return { ...prev, make: value, model: "", trim: "" };
      }
      if (name === "model") {
        return { ...prev, model: value, trim: "" };
      }
      if (name === "year_range") {
        return { ...prev, year_range: value, model: "", trim: "" };
      }
      return { ...prev, [name]: value };
    });
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoading(true);

    try {
      const payload = {
        purchase_state: formData.purchase_state,
        year_range: formData.year_range,
        make: formData.make,
        model: formData.model,
        trim: formData.trim,
        drivetrain: formData.drivetrain || null,
        msrp_cap: Number.parseFloat(formData.msrp_cap),
        target_otd: Number.parseFloat(formData.target_otd),
        finance_mode: formData.finance_mode,
        radius_miles: Number.parseInt(formData.radius_miles, 10),
        notes: formData.notes || null,
      };

      const response = await fetch(getApiUrl("/api/vehicle-requests"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        throw new Error("Failed to create request");
      }

      router.push("/app");
      router.refresh();
    } catch (error) {
      console.error(error);
      alert("Error creating request. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl py-8 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Link href="/app" className="mb-8 inline-flex items-center text-sm font-medium text-slate-400 transition hover:text-white">
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to Dashboard
      </Link>

      <div className="mb-8">
        <p className="mb-2 text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
          New-car Deal Rescue intake
        </p>
        <h1 className="mb-2 flex items-center gap-3 text-3xl font-bold tracking-tight text-white">
          <CarFront className="h-8 w-8 text-[var(--brand-teal)]" />
          Create Vehicle Request
        </h1>
        <p className="text-lg text-slate-300">
          Define the exact new vehicle, your clean target OTD, and the search radius. OTDZEN will
          bootstrap dealer threads, rescue incoming quotes, and compute a deterministic strategy.
        </p>
      </div>

      <div className="rounded-[2rem] border border-white/10 bg-[rgba(15,23,42,0.78)] p-8 backdrop-blur-md">
        <div className="mb-6 rounded-[1.5rem] border border-white/10 bg-white/5 p-4 text-sm text-slate-300">
          <p className="font-semibold text-white">Catalog-assisted intake</p>
          <p className="mt-2 text-slate-400">
            OTDZEN keeps the make list to major U.S. consumer brands, then refreshes models from the live NHTSA catalog. Your purchase state is required so dealer sourcing starts in the right market.
          </p>
        </div>

        {catalogError ? (
          <div className="mb-6 rounded-[1.5rem] border border-amber-300/20 bg-amber-300/10 p-4 text-sm text-amber-100">
            {catalogError}
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="space-y-6">
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Purchase state" help="Dealer sourcing starts here before expanding wider.">
              <select
                required
                name="purchase_state"
                value={formData.purchase_state}
                onChange={handleChange}
                className={`${inputClassName} appearance-none`}
              >
                <option value="">Select state</option>
                {US_STATE_OPTIONS.map((state) => (
                  <option key={state.code} value={state.code}>
                    {state.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Radius (Miles)" help="How far from the purchase state OTDZEN should search first.">
              <select name="radius_miles" value={formData.radius_miles} onChange={handleChange} className={`${inputClassName} appearance-none`}>
                <option value="50">Within 50 miles</option>
                <option value="100">Within 100 miles</option>
                <option value="250">Within 250 miles</option>
                <option value="500">Within 500 miles</option>
              </select>
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-6 md:grid-cols-4">
            <Field label="Year">
              {yearOptions.length > 0 ? (
                <select
                  required
                  name="year_range"
                  value={formData.year_range}
                  onChange={handleChange}
                  className={`${inputClassName} appearance-none`}
                >
                  <option value="">Select year</option>
                  {yearOptions.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  required
                  name="year_range"
                  value={formData.year_range}
                  onChange={handleChange}
                  placeholder="2026"
                  className={inputClassName}
                />
              )}
            </Field>
            <Field label="Make">
              {makeOptions.length > 0 ? (
                <select
                  required
                  name="make"
                  value={formData.make}
                  onChange={handleChange}
                  disabled={catalogBootstrapping}
                  className={`${inputClassName} appearance-none`}
                >
                  <option value="">{catalogBootstrapping ? "Loading makes..." : "Select make"}</option>
                  {makeOptions.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  required
                  name="make"
                  value={formData.make}
                  onChange={handleChange}
                  placeholder="Toyota"
                  className={inputClassName}
                />
              )}
            </Field>
            <Field label="Model">
              {modelOptions.length > 0 ? (
                <select
                  required
                  name="model"
                  value={formData.model}
                  onChange={handleChange}
                  disabled={modelsLoading || !formData.make}
                  className={`${inputClassName} appearance-none`}
                >
                  <option value="">
                    {!formData.make ? "Select make first" : modelsLoading ? "Loading models..." : "Select model"}
                  </option>
                  {modelOptions.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  required
                  name="model"
                  value={formData.model}
                  onChange={handleChange}
                  placeholder={modelsLoading ? "Loading models..." : formData.make ? "Enter model" : "Select make first"}
                  disabled={modelsLoading || (!formData.make && makeOptions.length > 0)}
                  className={inputClassName}
                />
              )}
            </Field>
            <Field
              label="Trim"
              help={
                trimSource === "openai_trim_suggestions"
                  ? "AI-suggested trim list for the selected vehicle. You can still type a custom trim."
                  : "Trim stays editable in case the catalog cannot infer a rare or newly released variant."
              }
            >
              <>
                <input
                  required
                  name="trim"
                  value={formData.trim}
                  onChange={handleChange}
                  list={trimOptions.length > 0 ? "vehicle-trim-options" : undefined}
                  placeholder={trimsLoading ? "Loading trim suggestions..." : "TRD Pro"}
                  className={inputClassName}
                />
                {trimOptions.length > 0 ? (
                  <datalist id="vehicle-trim-options">
                    {trimOptions.map((option) => (
                      <option key={option} value={option} />
                    ))}
                  </datalist>
                ) : null}
              </>
            </Field>
          </div>

          <div className="my-8 h-px bg-white/5" />

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Drivetrain" help="Optional, but useful for filtering inventory and quotes.">
              <select
                name="drivetrain"
                value={formData.drivetrain}
                onChange={handleChange}
                className={`${inputClassName} appearance-none`}
              >
                {DRIVETRAIN_OPTIONS.map((option) => (
                  <option key={option.label} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="MSRP Cap ($)" help="Maximum acceptable sticker price for this request.">
              <input required type="number" name="msrp_cap" value={formData.msrp_cap} onChange={handleChange} placeholder="55000" className={inputClassName} />
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Target Clean OTD ($)" help="The number you want after stripping suspicious add-ons.">
              <input required type="number" name="target_otd" value={formData.target_otd} onChange={handleChange} placeholder="52000" className={`${inputClassName} focus:border-emerald-300 focus:ring-emerald-300`} />
            </Field>
            <Field label="Finance Mode">
              <select name="finance_mode" value={formData.finance_mode} onChange={handleChange} className={`${inputClassName} appearance-none`}>
                <option value="cash">Cash / outside draft</option>
                <option value="finance">Dealership financing</option>
                <option value="lease">Lease</option>
              </select>
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-6">
            <Field label="Notes" help="Optional context the agent should preserve in dealer messaging.">
              <textarea
                name="notes"
                value={formData.notes}
                onChange={handleChange}
                rows={4}
                placeholder="Must have 4WD, no mandatory protection package, ready to buy this week."
                className={`${inputClassName} resize-none`}
              />
            </Field>
          </div>

          <div className="rounded-[1.5rem] border border-white/10 bg-white/5 p-4 text-sm text-slate-300">
            <p className="font-semibold text-white">What happens next</p>
            <ul className="mt-3 space-y-2 text-slate-400">
              <li>OTDZEN creates dealer conversations and policy-safe opening outreach.</li>
              <li>Uploads and inbound replies get parsed into a clean OTD compare table.</li>
              <li>The strategy engine computes a target range, strong-deal threshold, walk-away line, and next counter.</li>
            </ul>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-[1.4rem] border border-[var(--brand-teal)]/30 bg-[linear-gradient(135deg,rgba(18,181,203,0.3),rgba(18,181,203,0.16))] py-4 text-lg font-semibold text-white transition hover:bg-[linear-gradient(135deg,rgba(18,181,203,0.38),rgba(18,181,203,0.2))] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading ? "Starting Deal Rescue..." : "Start Deal Rescue"}
          </button>
        </form>
      </div>
    </div>
  );
}

function Field({
  label,
  children,
  help,
}: {
  label: string;
  children: React.ReactNode;
  help?: string;
}) {
  return (
    <div className="space-y-2">
      <label className="text-sm font-medium text-slate-300">{label}</label>
      {children}
      {help ? <p className="text-xs text-slate-500">{help}</p> : null}
    </div>
  );
}

const inputClassName =
  "w-full rounded-2xl border border-white/10 bg-black/30 px-4 py-2.5 text-white transition focus:border-[var(--brand-teal)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]";
