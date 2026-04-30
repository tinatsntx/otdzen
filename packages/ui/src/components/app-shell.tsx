import type { ReactNode } from "react";
import Link from "next/link";
import { cn } from "../lib/cn";
import { StatusChip } from "./status-chip";

export type AppSidebarItem = {
  href: string;
  label: string;
  icon?: ReactNode;
  active?: boolean;
};

export function PageShell({
  sidebar,
  topBar,
  children,
}: {
  sidebar: ReactNode;
  topBar: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen bg-[#f7f9fc]">
      <div
        className="min-h-screen md:grid"
        style={{ gridTemplateColumns: "17.5rem minmax(0, 1fr)" }}
      >
        {sidebar}
        <div className="flex min-w-0 flex-col">
          {topBar}
          <main className="mx-auto w-full max-w-[104rem] min-w-0 px-4 py-5 sm:px-6 md:px-8 md:py-7">
            {children}
          </main>
        </div>
      </div>
    </div>
  );
}

export function AppSidebar({
  brand,
  caption,
  items,
  footer,
}: {
  brand: ReactNode;
  caption: string;
  items: AppSidebarItem[];
  footer?: ReactNode;
}) {
  return (
    <aside className="m-3 rounded-[1.5rem] border border-[var(--border-soft)] bg-white p-3 shadow-[0_12px_30px_rgba(15,23,42,0.06)] md:sticky md:top-0 md:m-0 md:flex md:h-screen md:flex-col md:rounded-none md:border-0 md:border-r md:p-4 md:shadow-none">
      <div className="rounded-2xl border border-[var(--border-soft)] bg-[#fbfcfe] px-3 py-3 md:border-0 md:bg-transparent md:px-1 md:pb-5 md:pt-1">
        <div className="flex items-center gap-3">{brand}</div>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-[var(--brand-slate)] md:max-w-none">
          {caption}
        </p>
      </div>
      <nav className="mt-4 flex gap-2 overflow-x-auto pb-1 md:block md:space-y-1 md:overflow-visible md:pb-0">
        {items.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "group relative flex shrink-0 items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)] md:w-full",
              item.active
                ? "bg-[#eef3f8] text-[var(--brand-navy)]"
                : "text-[var(--brand-slate)] hover:bg-[#f3f6f9] hover:text-[var(--brand-navy)]",
            )}
          >
            {item.icon ? (
              <span
                className={cn(
                  "flex h-8 w-8 items-center justify-center rounded-lg border transition",
                  item.active
                    ? "border-[rgba(18,181,203,0.28)] bg-white text-[var(--brand-teal)]"
                    : "border-transparent bg-transparent text-[#65758b] group-hover:bg-white group-hover:text-[var(--brand-teal)]",
                )}
              >
                {item.icon}
              </span>
            ) : null}
            <span>{item.label}</span>
          </Link>
        ))}
      </nav>
      {footer ? (
        <div className="mt-5 border-t border-[var(--border-soft)] px-2 pt-5 md:mt-auto">
          {footer}
        </div>
      ) : null}
    </aside>
  );
}

export function TopStatusBar({
  title,
  subtitle,
  status,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  status?: { label: string; tone?: "neutral" | "info" | "success" | "warning" | "danger" }[];
  actions?: ReactNode;
}) {
  return (
    <header className="border-b border-[var(--border-soft)] bg-white/95 backdrop-blur">
      <div className="mx-auto flex w-full max-w-[104rem] flex-col gap-4 px-4 py-4 sm:px-6 md:px-8 md:py-5">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <label className="relative block w-full max-w-[28rem]">
            <span className="sr-only">Search</span>
            <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#7b8798]">
              <svg
                aria-hidden="true"
                className="h-4 w-4"
                fill="none"
                stroke="currentColor"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="2"
                viewBox="0 0 24 24"
              >
                <path d="m21 21-4.35-4.35" />
                <circle cx="11" cy="11" r="7" />
              </svg>
            </span>
            <input
              className="w-full rounded-xl border border-[var(--border-soft)] bg-[#f5f7fa] px-10 py-2.5 text-sm text-[var(--brand-navy)] placeholder:text-[#718096] outline-none transition focus:border-[rgba(18,181,203,0.55)] focus:bg-white focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]"
              placeholder="Search"
              type="search"
            />
          </label>
          {actions ? <div className="flex items-center gap-3">{actions}</div> : null}
        </div>
        <div className="flex flex-col gap-4 xl:flex-row xl:items-end xl:justify-between">
          <div className="space-y-2">
            <h1 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-[2rem]">
              {title}
            </h1>
            {subtitle ? (
              <p className="max-w-4xl text-sm leading-6 text-[var(--brand-slate)] sm:text-base">
                {subtitle}
              </p>
            ) : null}
          </div>
          {status?.length ? (
            <div className="flex flex-wrap gap-2">
              {status.map((item) => (
                <StatusChip key={item.label} tone={item.tone}>
                  {item.label}
                </StatusChip>
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
