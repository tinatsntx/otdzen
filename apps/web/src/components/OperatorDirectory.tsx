"use client";

import { useState } from "react";
import { KeyRound, ShieldCheck, UserPlus, UserRoundX, Users } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type { OperatorUserRecord } from "@/lib/types";

export default function OperatorDirectory({
  initialOperators,
}: {
  initialOperators: OperatorUserRecord[];
}) {
  const [operators, setOperators] = useState(initialOperators);
  const [createForm, setCreateForm] = useState({
    name: "",
    email: "",
    password: "",
    role: "operator",
  });
  const [createStatus, setCreateStatus] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [rotateTargetId, setRotateTargetId] = useState<number | null>(null);
  const [rotatePassword, setRotatePassword] = useState("");
  const [busyOperatorId, setBusyOperatorId] = useState<number | null>(null);

  async function createOperator(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setIsSubmitting(true);
    setCreateStatus(null);

    try {
      const res = await fetch(getApiUrl("/api/operator-users"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(createForm),
      });

      if (!res.ok) {
        const payload = (await res.json().catch(() => null)) as { detail?: string } | null;
        setCreateStatus(payload?.detail ?? "Failed to create operator.");
        return;
      }

      const created = (await res.json()) as OperatorUserRecord;
      setOperators((current) => [...current, created]);
      setCreateForm({
        name: "",
        email: "",
        password: "",
        role: "operator",
      });
      setCreateStatus("Operator created.");
    } catch (error) {
      console.error(error);
      setCreateStatus("Failed to create operator.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function updateStatus(operatorId: number, active: boolean) {
    setBusyOperatorId(operatorId);

    try {
      const res = await fetch(getApiUrl(`/api/operator-users/${operatorId}/status`), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ active }),
      });

      if (!res.ok) {
        return;
      }

      const updated = (await res.json()) as OperatorUserRecord;
      setOperators((current) =>
        current.map((operator) => (operator.id === operatorId ? updated : operator)),
      );
    } catch (error) {
      console.error(error);
    } finally {
      setBusyOperatorId(null);
    }
  }

  async function rotatePasswordForOperator(operatorId: number) {
    if (!rotatePassword.trim()) {
      return;
    }

    setBusyOperatorId(operatorId);

    try {
      const res = await fetch(getApiUrl(`/api/operator-users/${operatorId}/rotate-password`), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ password: rotatePassword }),
      });

      if (!res.ok) {
        return;
      }

      const updated = (await res.json()) as OperatorUserRecord;
      setOperators((current) =>
        current.map((operator) => (operator.id === operatorId ? updated : operator)),
      );
      setRotateTargetId(null);
      setRotatePassword("");
    } catch (error) {
      console.error(error);
    } finally {
      setBusyOperatorId(null);
    }
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[0.95fr_1.25fr]">
      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
            <UserPlus className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
              Admin action
            </p>
            <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">Add operator</h2>
          </div>
        </div>

        <form className="space-y-4" onSubmit={createOperator}>
          <Field
            label="Name"
            value={createForm.name}
            onChange={(value) => setCreateForm((current) => ({ ...current, name: value }))}
            placeholder="Morgan Operator"
            autoComplete="name"
          />
          <Field
            label="Email"
            type="email"
            value={createForm.email}
            onChange={(value) => setCreateForm((current) => ({ ...current, email: value }))}
            placeholder="operator@otdzen.app"
            autoComplete="username"
          />
          <Field
            label="Temporary password"
            type="password"
            value={createForm.password}
            onChange={(value) => setCreateForm((current) => ({ ...current, password: value }))}
            placeholder="Create a temporary password"
            autoComplete="new-password"
          />

          <div className="space-y-2">
            <label className="text-sm font-medium text-[var(--brand-navy)]">Role</label>
            <select
              value={createForm.role}
              onChange={(e) => setCreateForm((current) => ({ ...current, role: e.target.value }))}
              className={inputClassName}
            >
              <option value="operator">Operator</option>
              <option value="admin">Admin</option>
            </select>
          </div>

          {createStatus ? (
            <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]">
              {createStatus}
            </div>
          ) : null}

          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4" />
            {isSubmitting ? "Creating..." : "Create operator"}
          </button>
        </form>
      </section>

      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-xl bg-[var(--surface-mist)] p-3 text-[var(--brand-navy)]">
            <Users className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-slate)]">
              Directory
            </p>
            <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">Manage operators</h2>
          </div>
        </div>

        <div className="space-y-4">
          {operators.map((operator) => (
            <article
              key={operator.id}
              className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)]"
            >
              <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-3">
                    <h3 className="text-lg font-semibold text-[var(--brand-navy)]">{operator.name}</h3>
                    <span
                      className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.16em] ${
                        operator.active
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : "border-rose-200 bg-rose-50 text-rose-700"
                      }`}
                    >
                      {operator.active ? "Active" : "Disabled"}
                    </span>
                    <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                      {operator.role}
                    </span>
                  </div>
                  <p className="mt-2 text-sm text-[var(--brand-slate)]">{operator.email}</p>
                  <div className="mt-4 grid gap-3 text-sm text-[var(--brand-slate)] sm:grid-cols-2">
                    <p>Created: <LocalTimestamp value={operator.created_at} fallback="Never" /></p>
                    <p>Last login: <LocalTimestamp value={operator.last_login_at} fallback="Never" /></p>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busyOperatorId === operator.id}
                    onClick={() => updateStatus(operator.id, !operator.active)}
                    className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
                  >
                    <UserRoundX className="h-4 w-4 text-amber-600" />
                    {operator.active ? "Disable" : "Re-enable"}
                  </button>
                  <button
                    type="button"
                    disabled={busyOperatorId === operator.id}
                    onClick={() =>
                      setRotateTargetId((current) => (current === operator.id ? null : operator.id))
                    }
                    className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
                  >
                    <KeyRound className="h-4 w-4 text-[var(--brand-teal)]" />
                    Rotate password
                  </button>
                </div>
              </div>

              {rotateTargetId === operator.id ? (
                <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
                  <div className="flex flex-col gap-3 lg:flex-row">
                    <input
                      type="password"
                      value={rotatePassword}
                      onChange={(e) => setRotatePassword(e.target.value)}
                      placeholder="Enter a new temporary password"
                      autoComplete="new-password"
                      className={inputClassName}
                    />
                    <button
                      type="button"
                      disabled={busyOperatorId === operator.id || !rotatePassword.trim()}
                      onClick={() => rotatePasswordForOperator(operator.id)}
                      className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
                    >
                      <ShieldCheck className="h-4 w-4" />
                      Save password
                    </button>
                  </div>
                </div>
              ) : null}
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  placeholder,
  type = "text",
  autoComplete,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  type?: string;
  autoComplete?: string;
}) {
  return (
    <div className="space-y-2">
      <label className="text-sm font-medium text-[var(--brand-navy)]">{label}</label>
      <input
        required
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        autoComplete={autoComplete}
        className={inputClassName}
      />
    </div>
  );
}

const inputClassName =
  "w-full rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-[var(--brand-navy)] placeholder:text-[var(--slate-cool)] transition focus:border-[rgba(18,181,203,0.65)] focus:outline-none focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]";
