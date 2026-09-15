import "server-only";

import { cookies } from "next/headers";
import { cache } from "react";
import { getApiUrl } from "@/lib/api";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";

type FetchApiJsonOptions = RequestInit & {
  timeoutMs?: number;
};

const getDefaultInternalApiHeaderEntries = cache(async (): Promise<Array<[string, string]>> => {
  const headers = new Headers();
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;

  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  const cookieStore = await cookies();
  const operatorToken = cookieStore.get(OPERATOR_SESSION_COOKIE)?.value;
  const operatorSession = await getOperatorSession(operatorToken);
  if (operatorSession) {
    headers.set("x-otdzen-operator-email", operatorSession.email);
    headers.set("x-otdzen-operator-name", operatorSession.name);
    headers.set("x-otdzen-operator-role", operatorSession.role);
    if (operatorSession.sessionVersion > 0) {
      headers.set("x-otdzen-operator-session-version", String(operatorSession.sessionVersion));
    }
    if (operatorToken) {
      headers.set("x-otdzen-operator-token", operatorToken);
    }
    return Array.from(headers.entries());
  }

  const buyerSession = await getBuyerSession(cookieStore.get(BUYER_SESSION_COOKIE)?.value);
  if (buyerSession) {
    headers.set("x-otdzen-buyer-id", String(buyerSession.id));
    headers.set("x-otdzen-buyer-email", buyerSession.email);
    headers.set("x-otdzen-buyer-name", buyerSession.legalName);
    headers.set("x-otdzen-buyer-session-version", String(buyerSession.sessionVersion));
  }

  return Array.from(headers.entries());
});

async function getInternalApiHeaders(initHeaders?: HeadersInit): Promise<Headers> {
  const headers = new Headers(initHeaders);
  for (const [key, value] of await getDefaultInternalApiHeaderEntries()) {
    headers.set(key, value);
  }
  return headers;
}

export class ApiRequestError extends Error {
  readonly status: number | null;
  readonly path: string;

  constructor(path: string, message: string, status: number | null = null) {
    super(message);
    this.name = "ApiRequestError";
    this.path = path;
    this.status = status;
  }
}

/**
 * Strict variant of fetchApiJson: throws ApiRequestError instead of returning
 * null so route-level error boundaries can render a failure state instead of
 * silently showing empty data.
 */
export async function fetchApiJsonStrict<T>(path: string, init?: FetchApiJsonOptions): Promise<T> {
  const { timeoutMs = 8_000, ...requestInit } = init ?? {};
  const signal =
    requestInit.signal ??
    (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function"
      ? AbortSignal.timeout(timeoutMs)
      : undefined);

  let res: Response;
  try {
    res = await fetch(getApiUrl(path), {
      ...requestInit,
      cache: requestInit.cache ?? "no-store",
      headers: await getInternalApiHeaders(requestInit.headers),
      signal,
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    throw new ApiRequestError(path, `API request failed for ${path}: ${message}`);
  }

  if (!res.ok) {
    let bodyPreview = "";
    try {
      bodyPreview = (await res.text()).slice(0, 400);
    } catch {
      bodyPreview = "";
    }
    throw new ApiRequestError(
      path,
      `API request returned ${res.status} for ${path}: ${bodyPreview || res.statusText}`,
      res.status,
    );
  }

  return (await res.json()) as T;
}

export async function fetchApiJson<T>(path: string, init?: FetchApiJsonOptions): Promise<T | null> {
  const { timeoutMs = 8_000, ...requestInit } = init ?? {};
  const signal =
    requestInit.signal ??
    (typeof AbortSignal !== "undefined" && typeof AbortSignal.timeout === "function"
      ? AbortSignal.timeout(timeoutMs)
      : undefined);

  try {
    const res = await fetch(getApiUrl(path), {
      ...requestInit,
      cache: requestInit.cache ?? "no-store",
      headers: await getInternalApiHeaders(requestInit.headers),
      signal,
    });

    if (!res.ok) {
      let bodyPreview = "";
      try {
        bodyPreview = (await res.text()).slice(0, 400);
      } catch {
        bodyPreview = "";
      }
      console.error(`API request returned ${res.status} for ${path}`, {
        method: requestInit.method ?? "GET",
        status: res.status,
        statusText: res.statusText,
        bodyPreview,
      });
      return null;
    }

    return (await res.json()) as T;
  } catch (error) {
    const normalizedError =
      error instanceof Error
        ? {
            name: error.name,
            message: error.message,
          }
        : { message: String(error) };
    console.error(`Failed API request for ${path}:`, {
      method: requestInit.method ?? "GET",
      ...normalizedError,
    });
    return null;
  }
}
