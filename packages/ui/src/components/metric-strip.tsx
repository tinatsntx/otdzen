import type { ReactNode } from "react";
import { Surface } from "./surface";

export type MetricStripItem = {
  label: string;
  value: ReactNode;
  detail?: string;
  emphasis?: "default" | "accent";
  key?: string;
};

export function MetricStrip({ items }: { items: MetricStripItem[] }) {
  return (
    <div className="grid auto-rows-fr grid-cols-[repeat(auto-fit,minmax(16rem,1fr))] gap-4">
      {items.map((item, index) => (
        <Surface
          key={item.key ?? `${item.label}-${index}`}
          tone={item.emphasis === "accent" ? "accent" : "default"}
          padding="sm"
          className="flex h-full min-w-0 flex-col"
        >
          <p className="text-[0.72rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
            {item.label}
          </p>
          <p className="mt-3 break-words text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">
            {item.value}
          </p>
          {item.detail ? (
            <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{item.detail}</p>
          ) : null}
        </Surface>
      ))}
    </div>
  );
}
