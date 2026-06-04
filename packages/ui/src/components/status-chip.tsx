import type { HTMLAttributes } from "react";
import { cn } from "../lib/cn";

type StatusTone = "neutral" | "info" | "success" | "warning" | "danger";

const toneClassName: Record<StatusTone, string> = {
  neutral: "border-[var(--border-soft)] bg-white text-[var(--brand-slate)]",
  info: "border-[rgba(18,181,203,0.18)] bg-[rgba(18,181,203,0.1)] text-[#0b7f92]",
  success: "border-[rgba(34,197,94,0.22)] bg-[rgba(34,197,94,0.12)] text-[#166534]",
  warning: "border-[rgba(217,119,6,0.18)] bg-[rgba(245,158,11,0.12)] text-[#92400e]",
  danger: "border-[rgba(220,38,38,0.18)] bg-[rgba(239,68,68,0.1)] text-[#991b1b]",
};

export function StatusChip({
  className,
  tone = "neutral",
  ...props
}: HTMLAttributes<HTMLSpanElement> & {
  tone?: StatusTone;
}) {
  return (
    <span
      className={cn(
        "inline-flex max-w-full items-center gap-2 rounded-full border px-3 py-1 text-left text-[0.72rem] font-semibold uppercase leading-5 tracking-[0.16em] break-words whitespace-normal",
        toneClassName[tone],
        className,
      )}
      {...props}
    />
  );
}
