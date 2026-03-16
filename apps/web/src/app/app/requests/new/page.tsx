"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, CarFront } from "lucide-react";
import { getApiUrl } from "@/lib/api";

export default function NewRequestPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);

  const [formData, setFormData] = useState({
    year_range: "",
    make: "",
    model: "",
    trim: "",
    drivetrain: "",
    msrp_cap: "",
    target_otd: "",
    finance_mode: "cash",
    radius_miles: "50",
  });

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);

    try {
      const payload = {
        buyer_id: 1,
        year_range: formData.year_range,
        make: formData.make,
        model: formData.model,
        trim: formData.trim,
        drivetrain: formData.drivetrain || null,
        msrp_cap: parseFloat(formData.msrp_cap),
        target_otd: parseFloat(formData.target_otd),
        finance_mode: formData.finance_mode,
        radius_miles: parseInt(formData.radius_miles, 10),
      };

      const res = await fetch(getApiUrl("/api/vehicle-requests"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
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
          Buyer intake
        </p>
        <h1 className="mb-2 flex items-center gap-3 text-3xl font-bold tracking-tight text-white">
          <CarFront className="h-8 w-8 text-[var(--brand-teal)]" />
          New Vehicle Request
        </h1>
        <p className="text-lg text-slate-300">
          Define the exact vehicle, the target out-the-door number, and the buying radius.
          OTDZEN will handle sourcing and dealer outreach from there.
        </p>
      </div>

      <div className="rounded-[2rem] border border-white/10 bg-[rgba(15,23,42,0.78)] p-8 backdrop-blur-md">
        <form onSubmit={handleSubmit} className="space-y-6">
          <div className="grid grid-cols-1 gap-6 md:grid-cols-4">
            <Field label="Year">
              <input
                required
                name="year_range"
                value={formData.year_range}
                onChange={handleChange}
                placeholder="2026"
                className={inputClassName}
              />
            </Field>
            <Field label="Make">
              <input
                required
                name="make"
                value={formData.make}
                onChange={handleChange}
                placeholder="e.g. Toyota"
                className={inputClassName}
              />
            </Field>
            <Field label="Model">
              <input
                required
                name="model"
                value={formData.model}
                onChange={handleChange}
                placeholder="e.g. 4Runner"
                className={inputClassName}
              />
            </Field>
            <Field label="Trim">
              <input
                required
                name="trim"
                value={formData.trim}
                onChange={handleChange}
                placeholder="e.g. TRD Pro"
                className={inputClassName}
              />
            </Field>
          </div>

          <div className="my-8 h-px bg-white/5" />

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Drivetrain" help="Optional, but useful for narrowing inventory and offers.">
              <input
                name="drivetrain"
                value={formData.drivetrain}
                onChange={handleChange}
                placeholder="4WD, AWD, FWD"
                className={inputClassName}
              />
            </Field>
            <Field label="MSRP Cap ($)" help="Maximum acceptable window sticker price.">
              <input
                required
                type="number"
                name="msrp_cap"
                value={formData.msrp_cap}
                onChange={handleChange}
                placeholder="55000"
                className={inputClassName}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Target Out-The-Door ($)" help="Your desired final price including all taxes and fees.">
              <input
                required
                type="number"
                name="target_otd"
                value={formData.target_otd}
                onChange={handleChange}
                placeholder="52000"
                className={`${inputClassName} focus:border-emerald-300 focus:ring-emerald-300`}
              />
            </Field>
            <Field label="Finance Mode">
              <select
                name="finance_mode"
                value={formData.finance_mode}
                onChange={handleChange}
                className={`${inputClassName} appearance-none`}
              >
                <option value="cash">Cash Purchase / Outside Draft</option>
                <option value="finance">Dealership Financing</option>
                <option value="lease">Lease</option>
              </select>
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-6 pb-4 md:grid-cols-2">
            <Field label="Radius (Miles)">
              <select
                name="radius_miles"
                value={formData.radius_miles}
                onChange={handleChange}
                className={`${inputClassName} appearance-none`}
              >
                <option value="50">Within 50 miles</option>
                <option value="100">Within 100 miles</option>
                <option value="250">Within 250 miles</option>
                <option value="500">Within 500 miles</option>
              </select>
            </Field>
            <div className="rounded-[1.5rem] border border-white/10 bg-white/5 p-4 text-sm text-slate-300">
              <p className="font-semibold text-white">What happens next</p>
              <ul className="mt-3 space-y-2 text-slate-400">
                <li>OTDZEN creates masked dealer conversations.</li>
                <li>Quotes get normalized into a clean OTD breakdown.</li>
                <li>You only step in for deposits, credit, title, or signature decisions.</li>
              </ul>
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-[1.4rem] border border-[var(--brand-teal)]/30 bg-[linear-gradient(135deg,rgba(18,181,203,0.3),rgba(18,181,203,0.16))] py-4 text-lg font-semibold text-white transition hover:bg-[linear-gradient(135deg,rgba(18,181,203,0.38),rgba(18,181,203,0.2))] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading ? "Initializing Search..." : "Start Agent Search"}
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
