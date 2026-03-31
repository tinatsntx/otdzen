import { Surface } from "./surface";

export type MetricStripItem = {
  label: string;
  value: string;
  detail?: string;
  emphasis?: "default" | "accent";
};

export function MetricStrip({ items }: { items: MetricStripItem[] }) {
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {items.map((item) => (
        <Surface
          key={`${item.label}-${item.value}`}
          tone={item.emphasis === "accent" ? "accent" : "default"}
          padding="sm"
          className="h-full"
        >
          <p className="text-[0.72rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
            {item.label}
          </p>
          <p className="mt-3 text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">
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
