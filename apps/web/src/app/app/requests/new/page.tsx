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
    radius_miles: "100",
    notes: "",
  });

  const handleChange = (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    const { name, value } = event.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setLoading(true);

    try {
      const payload = {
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
        <form onSubmit={handleSubmit} className="space-y-6">
          <div className="grid grid-cols-1 gap-6 md:grid-cols-4">
            <Field label="Year">
              <input required name="year_range" value={formData.year_range} onChange={handleChange} placeholder="2026" className={inputClassName} />
            </Field>
            <Field label="Make">
              <input required name="make" value={formData.make} onChange={handleChange} placeholder="Toyota" className={inputClassName} />
            </Field>
            <Field label="Model">
              <input required name="model" value={formData.model} onChange={handleChange} placeholder="4Runner" className={inputClassName} />
            </Field>
            <Field label="Trim">
              <input required name="trim" value={formData.trim} onChange={handleChange} placeholder="TRD Pro" className={inputClassName} />
            </Field>
          </div>

          <div className="my-8 h-px bg-white/5" />

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Drivetrain" help="Optional, but useful for filtering inventory and quotes.">
              <input name="drivetrain" value={formData.drivetrain} onChange={handleChange} placeholder="4WD, AWD, FWD" className={inputClassName} />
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

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Radius (Miles)">
              <select name="radius_miles" value={formData.radius_miles} onChange={handleChange} className={`${inputClassName} appearance-none`}>
                <option value="50">Within 50 miles</option>
                <option value="100">Within 100 miles</option>
                <option value="250">Within 250 miles</option>
                <option value="500">Within 500 miles</option>
              </select>
            </Field>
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
