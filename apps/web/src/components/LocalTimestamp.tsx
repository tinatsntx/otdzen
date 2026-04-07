"use client";

import { useEffect, useState } from "react";

type LocalTimestampProps = {
  value: string | null;
  fallback?: string;
  className?: string;
  includeTimeZone?: boolean;
};

function formatTimestamp(
  value: string | null,
  {
    fallback,
    includeTimeZone,
    timeZone,
  }: {
    fallback: string;
    includeTimeZone: boolean;
    timeZone?: string;
  },
): string {
  if (!value) {
    return fallback;
  }

  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) {
    return value;
  }

  const formatter = new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    ...(includeTimeZone ? { timeZoneName: "short" } : {}),
    ...(timeZone ? { timeZone } : {}),
  });
  return formatter.format(parsed);
}

export default function LocalTimestamp({
  value,
  fallback = "Unknown time",
  className,
  includeTimeZone = true,
}: LocalTimestampProps) {
  const [clientLabel, setClientLabel] = useState<string | null>(null);

  useEffect(() => {
    setClientLabel(formatTimestamp(value, { fallback, includeTimeZone }));
  }, [fallback, includeTimeZone, value]);

  if (!value) {
    return <span className={className}>{fallback}</span>;
  }

  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) {
    return <span className={className}>{value}</span>;
  }

  const serverLabel = formatTimestamp(value, {
    fallback,
    includeTimeZone,
    timeZone: "UTC",
  });

  return (
    <time
      className={className}
      dateTime={parsed.toISOString()}
      suppressHydrationWarning
      title={parsed.toISOString()}
    >
      {clientLabel ?? serverLabel}
    </time>
  );
}
