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
    <div className="min-h-screen bg-[var(--page-background)]">
      <div className="mx-auto grid min-h-screen max-w-[96rem] gap-6 px-4 py-4 lg:grid-cols-[18rem_minmax(0,1fr)] lg:px-6 lg:py-6">
        {sidebar}
        <div className="flex min-w-0 flex-col gap-6">
          {topBar}
          <main className="min-w-0">{children}</main>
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
    <aside className="rounded-[2rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_24px_60px_rgba(15,23,42,0.08)]">
      <div className="border-b border-[var(--border-soft)] px-2 pb-5">
        <div className="flex items-center gap-3">{brand}</div>
        <p className="mt-4 text-sm leading-6 text-[var(--brand-slate)]">{caption}</p>
      </div>
      <nav className="mt-5 space-y-1">
        {items.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={cn(
              "flex items-center gap-3 rounded-2xl px-3 py-3 text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)]",
              item.active
                ? "bg-[var(--surface-muted)] text-[var(--brand-navy)]"
                : "text-[var(--brand-slate)] hover:bg-[var(--surface-muted)] hover:text-[var(--brand-navy)]",
            )}
          >
            {item.icon ? (
              <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-white text-[var(--brand-teal)] shadow-[0_8px_20px_rgba(15,23,42,0.06)]">
                {item.icon}
              </span>
            ) : null}
            <span>{item.label}</span>
          </Link>
        ))}
      </nav>
      {footer ? <div className="mt-6 border-t border-[var(--border-soft)] px-2 pt-5">{footer}</div> : null}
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
    <header className="rounded-[2rem] border border-[var(--border-soft)] bg-white p-5 shadow-[0_24px_60px_rgba(15,23,42,0.08)]">
      <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
        <div className="space-y-2">
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-3xl">
            {title}
          </h1>
          {subtitle ? (
            <p className="max-w-3xl text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
              {subtitle}
            </p>
          ) : null}
        </div>
        {actions ? <div className="flex items-center gap-3">{actions}</div> : null}
      </div>
      {status?.length ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {status.map((item) => (
            <StatusChip key={item.label} tone={item.tone}>
              {item.label}
            </StatusChip>
          ))}
        </div>
      ) : null}
    </header>
  );
}
