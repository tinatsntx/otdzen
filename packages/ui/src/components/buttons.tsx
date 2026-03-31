import type { ButtonHTMLAttributes, ReactNode } from "react";
import Link from "next/link";
import { cn } from "../lib/cn";

type ButtonTone = "primary" | "secondary" | "ghost";
type ButtonSize = "sm" | "md" | "lg";

type ButtonStyleOptions = {
  tone?: ButtonTone;
  size?: ButtonSize;
  fullWidth?: boolean;
};

const toneClassName: Record<ButtonTone, string> = {
  primary:
    "border-transparent bg-[var(--brand-teal)] text-white shadow-[0_18px_40px_rgba(18,181,203,0.18)] hover:bg-[#0fa6bb]",
  secondary:
    "border-[var(--border-soft)] bg-white text-[var(--brand-navy)] hover:border-[var(--brand-navy)]/16 hover:bg-[var(--surface-muted)]",
  ghost:
    "border-transparent bg-transparent text-[var(--brand-navy)] hover:bg-[var(--surface-muted)]",
};

const sizeClassName: Record<ButtonSize, string> = {
  sm: "min-h-10 px-4 text-sm",
  md: "min-h-11 px-5 text-sm",
  lg: "min-h-12 px-6 text-base",
};

export function buttonClassName({
  tone = "primary",
  size = "md",
  fullWidth = false,
}: ButtonStyleOptions = {}) {
  return cn(
    "inline-flex items-center justify-center gap-2 rounded-full border font-medium transition duration-150 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)] disabled:pointer-events-none disabled:opacity-50",
    toneClassName[tone],
    sizeClassName[size],
    fullWidth && "w-full",
  );
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> &
  ButtonStyleOptions & {
    leadingIcon?: ReactNode;
    trailingIcon?: ReactNode;
  };

function ButtonBase({
  className,
  children,
  leadingIcon,
  trailingIcon,
  tone,
  size,
  fullWidth,
  ...props
}: ButtonProps) {
  return (
    <button
      className={cn(buttonClassName({ tone, size, fullWidth }), className)}
      {...props}
    >
      {leadingIcon}
      {children}
      {trailingIcon}
    </button>
  );
}

export function PrimaryButton(props: ButtonProps) {
  return <ButtonBase tone="primary" {...props} />;
}

export function SecondaryButton(props: ButtonProps) {
  return <ButtonBase tone="secondary" {...props} />;
}

export function GhostButton(props: ButtonProps) {
  return <ButtonBase tone="ghost" {...props} />;
}

type ButtonLinkProps = ButtonStyleOptions & {
  href: string;
  children: ReactNode;
  className?: string;
};

export function ButtonLink({
  href,
  children,
  className,
  tone = "primary",
  size = "md",
  fullWidth = false,
}: ButtonLinkProps) {
  return (
    <Link
      href={href}
      className={cn(buttonClassName({ tone, size, fullWidth }), className)}
    >
      {children}
    </Link>
  );
}
