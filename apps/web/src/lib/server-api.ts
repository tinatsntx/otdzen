import "server-only";

import { getApiUrl } from "@/lib/api";

function getInternalApiHeaders(initHeaders?: HeadersInit): Headers {
  const headers = new Headers(initHeaders);
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;

  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  return headers;
}

export async function fetchApiJson<T>(path: string, init?: RequestInit): Promise<T | null> {
  const res = await fetch(getApiUrl(path), {
    ...init,
    cache: init?.cache ?? "no-store",
    headers: getInternalApiHeaders(init?.headers),
  });

  if (!res.ok) {
    return null;
  }

  return (await res.json()) as T;
}
