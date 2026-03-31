import Link from "next/link";
import { cn } from "../lib/cn";

export type SegmentedControlOption = {
  label: string;
  href: string;
  active?: boolean;
};

export function SegmentedControl({
  options,
  className,
}: {
  options: SegmentedControlOption[];
  className?: string;
}) {
  return (
    <div
      className={cn(
        "inline-flex rounded-full border border-[var(--border-soft)] bg-[var(--surface-muted)] p-1",
        className,
      )}
    >
      {options.map((option) => (
        <Link
          key={option.href}
          href={option.href}
          className={cn(
            "rounded-full px-4 py-2 text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)]",
            option.active
              ? "bg-white text-[var(--brand-navy)] shadow-[0_8px_18px_rgba(15,23,42,0.08)]"
              : "text-[var(--brand-slate)] hover:text-[var(--brand-navy)]",
          )}
        >
          {option.label}
        </Link>
      ))}
    </div>
  );
}
