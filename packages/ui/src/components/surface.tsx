import type { HTMLAttributes } from "react";
import { cn } from "../lib/cn";

type SurfaceTone = "default" | "muted" | "accent" | "plain";
type SurfacePadding = "sm" | "md" | "lg";

const toneClassName: Record<SurfaceTone, string> = {
  default:
    "border-[var(--border-soft)] bg-white shadow-[0_1px_2px_rgba(15,23,42,0.05)]",
  muted:
    "border-[var(--border-soft)] bg-[#f8fafc] shadow-none",
  accent:
    "border-[rgba(18,181,203,0.2)] bg-[#f7fdfe] shadow-[0_1px_2px_rgba(15,23,42,0.05)]",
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
        "rounded-[1.15rem] border sm:rounded-[1.35rem]",
        toneClassName[tone],
        paddingClassName[padding],
        className,
      )}
      {...props}
    />
  );
}
