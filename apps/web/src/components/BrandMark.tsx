import { cn } from "@/lib/utils";

export default function BrandMark({
  className,
  title = "OTDZEN",
}: {
  className?: string;
  title?: string;
}) {
  return (
    <svg
      aria-label={title}
      className={cn("h-10 w-10 shrink-0", className)}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
    >
      <rect x="4" y="4" width="56" height="56" rx="14" fill="#0F172A" />
      <path
        d="M22 17H41C44.866 17 48 20.134 48 24V38.356C48 40.861 46.664 43.176 44.5 44.427L32.5 51.364C30.953 52.258 29.047 52.258 27.5 51.364L15.5 44.427C13.336 43.176 12 40.861 12 38.356V24C12 20.134 15.134 17 19 17H22Z"
        stroke="#12B5CB"
        strokeWidth="3.25"
        strokeLinejoin="round"
      />
      <circle cx="46.5" cy="18.5" r="4.5" fill="#EAF6F8" />
      <circle cx="41.5" cy="24.5" r="3.5" fill="#12B5CB" />
      <path d="M22 26H36" stroke="#EAF6F8" strokeWidth="3" strokeLinecap="round" />
      <path d="M22 33H32" stroke="#EAF6F8" strokeWidth="3" strokeLinecap="round" />
      <circle cx="39.5" cy="26.5" r="8.25" stroke="#12B5CB" strokeOpacity="0.35" strokeWidth="2.5" />
    </svg>
  );
}
