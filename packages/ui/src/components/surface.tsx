import type { HTMLAttributes } from "react";
import { cn } from "../lib/cn";

type SurfaceTone = "default" | "muted" | "accent" | "plain";
type SurfacePadding = "sm" | "md" | "lg";

const toneClassName: Record<SurfaceTone, string> = {
  default:
    "border-[var(--border-soft)] bg-white shadow-[0_24px_60px_rgba(15,23,42,0.08)]",
  muted:
    "border-[var(--border-soft)] bg-[var(--surface-muted)] shadow-[0_20px_44px_rgba(15,23,42,0.05)]",
  accent:
    "border-[rgba(18,181,203,0.18)] bg-[linear-gradient(180deg,rgba(255,255,255,0.98),rgba(234,246,248,0.98))] shadow-[0_24px_60px_rgba(15,23,42,0.08)]",
  plain: "border-transparent bg-transparent shadow-none",
};

const paddingClassName: Record<SurfacePadding, string> = {
  sm: "p-4",
  md: "p-6",
  lg: "p-8",
};

export function Surface({
  className,
  tone = "default",
  padding = "md",
  ...props
}: HTMLAttributes<HTMLDivElement> & {
  tone?: SurfaceTone;
  padding?: SurfacePadding;
}) {
  return (
    <div
      className={cn(
        "rounded-[1.75rem] border",
        toneClassName[tone],
        paddingClassName[padding],
        className,
      )}
      {...props}
    />
  );
}
