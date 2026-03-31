import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "../lib/cn";
import { Surface } from "./surface";

export function InfoCard({
  title,
  body,
  action,
  className,
}: HTMLAttributes<HTMLDivElement> & {
  title: ReactNode;
  body: ReactNode;
  action?: ReactNode;
}) {
  return (
    <Surface className={cn("h-full", className)} tone="default" padding="md">
      <div className="space-y-3">
        <h3 className="text-lg font-semibold text-[var(--brand-navy)]">{title}</h3>
        <p className="text-sm leading-7 text-[var(--brand-slate)]">{body}</p>
        {action ? <div>{action}</div> : null}
      </div>
    </Surface>
  );
}

export function FeatureCard({
  icon,
  title,
  body,
  className,
}: HTMLAttributes<HTMLDivElement> & {
  icon?: ReactNode;
  title: ReactNode;
  body: ReactNode;
}) {
  return (
    <Surface className={cn("h-full", className)} tone="muted" padding="md">
      <div className="space-y-4">
        {icon ? (
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white text-[var(--brand-teal)] shadow-[0_10px_20px_rgba(15,23,42,0.06)]">
            {icon}
          </div>
        ) : null}
        <div className="space-y-2">
          <h3 className="text-lg font-semibold text-[var(--brand-navy)]">{title}</h3>
          <p className="text-sm leading-7 text-[var(--brand-slate)]">{body}</p>
        </div>
      </div>
    </Surface>
  );
}

export function TrustBanner({
  title,
  body,
  className,
}: HTMLAttributes<HTMLDivElement> & {
  title: ReactNode;
  body: ReactNode;
}) {
  return (
    <Surface className={cn(className)} tone="accent" padding="md">
      <p className="text-sm font-semibold text-[var(--brand-navy)]">{title}</p>
      <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{body}</p>
    </Surface>
  );
}
