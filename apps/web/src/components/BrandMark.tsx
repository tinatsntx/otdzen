import Image from "next/image";
import { cn } from "@/lib/utils";

type BrandMarkVariant = "horizontal" | "mark";
type BrandMarkTone = "light" | "reverse";

const brandAssets: Record<
  BrandMarkVariant,
  Record<BrandMarkTone, { height: number; src: string; width: number }>
> = {
  horizontal: {
    light: { height: 300, src: "/otdzen-logo-horizontal-light.svg", width: 1120 },
    reverse: { height: 300, src: "/otdzen-logo-horizontal-reverse.svg", width: 1120 },
  },
  mark: {
    light: { height: 256, src: "/otdzen-icon-mark-light.svg", width: 256 },
    reverse: { height: 256, src: "/otdzen-icon-mark-reverse.svg", width: 256 },
  },
};

export default function BrandMark({
  className,
  priority = false,
  title = "OTDZEN",
  tone = "light",
  variant = "mark",
}: {
  className?: string;
  priority?: boolean;
  title?: string;
  tone?: BrandMarkTone;
  variant?: BrandMarkVariant;
}) {
  const asset = brandAssets[variant][tone];

  return (
    <Image
      alt={title}
      className={cn(
        "shrink-0 object-contain",
        variant === "horizontal" ? "h-12 w-auto" : "h-10 w-10",
        className,
      )}
      height={asset.height}
      priority={priority}
      src={asset.src}
      unoptimized
      width={asset.width}
    />
  );
}
