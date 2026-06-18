import { Fragment, type ReactNode } from "react";
import Link from "next/link";
import { cn } from "../lib/cn";
import { StatusChip } from "./status-chip";

export type AppSidebarItem = {
  href: string;
  label: string;
  icon?: ReactNode;
  active?: boolean;
  section?: string;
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
    <div className="app-shell min-h-screen bg-white">
      <div className="app-shell__frame min-h-screen">
        {sidebar}
        <div className="app-shell__content flex min-w-0 flex-col">
          {topBar}
          <main className="app-shell__main mx-auto w-full max-w-[104rem] min-w-0 px-4 py-5 sm:px-6">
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
  const activeItem = items.find((item) => item.active);
  const renderItems = (scope: "desktop" | "mobile") =>
    items.map((item, index) => (
      <Fragment key={`${scope}-${item.href}`}>
        {item.section && item.section !== items[index - 1]?.section ? (
          <p className="app-sidebar__section mt-5 px-2 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)] first:mt-0">
            {item.section}
          </p>
        ) : null}
        <Link
          href={item.href}
          onClick={
            scope === "mobile"
              ? (event) => {
                  const menu = event.currentTarget.closest("details");
                  if (menu) {
                    window.setTimeout(() => menu.removeAttribute("open"), 0);
                  }
                }
              : undefined
          }
          data-active={item.active ? "true" : undefined}
          aria-current={item.active ? "page" : undefined}
          className={cn(
            "app-sidebar__nav-item group relative flex min-w-0 shrink-0 items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)]",
            item.active
              ? "bg-[#eef3f8] text-[var(--brand-navy)]"
              : "text-[var(--brand-slate)] hover:bg-[#f3f6f9] hover:text-[var(--brand-navy)]",
          )}
        >
          {item.icon ? (
            <span
              className={cn(
                "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition",
                item.active
                  ? "border-[rgba(18,181,203,0.28)] bg-white text-[var(--brand-teal)]"
                  : "border-transparent bg-transparent text-[#65758b] group-hover:bg-white group-hover:text-[var(--brand-teal)]",
              )}
            >
              {item.icon}
            </span>
          ) : null}
          <span className="min-w-0 break-words">{item.label}</span>
        </Link>
      </Fragment>
    ));

  return (
    <aside className="app-sidebar m-3 rounded-[1.5rem] border border-[var(--border-soft)] bg-white p-3 shadow-[0_12px_30px_rgba(15,23,42,0.06)]">
      <div className="app-sidebar__brand rounded-2xl border border-[var(--border-soft)] bg-[#fbfcfe] px-3 py-3">
        <div className="flex items-center gap-3">{brand}</div>
        <p className="app-sidebar__caption mt-3 max-w-2xl text-sm leading-6 text-[var(--brand-slate)]">
          {caption}
        </p>
      </div>
      <details className="app-sidebar__mobile-menu">
        <summary>
          <span className="shrink-0">Menu</span>
          <span className="min-w-0 break-words text-right">{activeItem?.label ?? "Open navigation"}</span>
        </summary>
        <nav className="app-sidebar__mobile-nav">{renderItems("mobile")}</nav>
      </details>
      <nav className="app-sidebar__nav mt-4 flex gap-2 overflow-x-auto pb-1">
        {renderItems("desktop")}
      </nav>
      {footer ? (
        <div className="app-sidebar__footer mt-5 border-t border-[var(--border-soft)] px-2 pt-5">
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
    <header className="app-topbar border-b border-[var(--border-soft)] bg-white">
      <div className="app-topbar__inner mx-auto flex w-full max-w-[104rem] min-w-0 flex-col gap-4 px-4 py-4 sm:px-6">
        <div className="app-topbar__utility-row flex min-w-0 flex-col gap-3">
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
          {actions ? <div className="flex min-w-0 shrink-0 flex-wrap items-center justify-end gap-3">{actions}</div> : null}
        </div>
        <div className="app-topbar__title-row flex min-w-0 flex-col gap-4">
          <div className="min-w-0 space-y-2">
            <h1 className="break-words text-2xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-[2rem]">
              {title}
            </h1>
            {subtitle ? (
              <p className="max-w-4xl break-words text-sm leading-6 text-[var(--brand-slate)] sm:text-base">
                {subtitle}
              </p>
            ) : null}
          </div>
          {status?.length ? (
            <div className="flex min-w-0 flex-wrap gap-2">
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
