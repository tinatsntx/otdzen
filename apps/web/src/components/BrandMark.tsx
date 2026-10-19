import Image from "next/image";
import { cn } from "@/lib/utils";

type BrandMarkVariant = "horizontal" | "mark";

const brandAssets: Record<BrandMarkVariant, { height: number; src: string; width: number }> = {
  horizontal: { height: 300, src: "/otdzen-logo-horizontal-light.svg", width: 1120 },
  mark: { height: 256, src: "/otdzen-icon-mark-light.svg", width: 256 },
};

export default function BrandMark({
  className,
  priority = false,
  title = "OTDZEN",
  variant = "mark",
}: {
  className?: string;
  priority?: boolean;
  title?: string;
  variant?: BrandMarkVariant;
}) {
  const asset = brandAssets[variant];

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
