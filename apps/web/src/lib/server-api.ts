import "server-only";

import { cookies } from "next/headers";
import { getApiUrl } from "@/lib/api";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";

async function getInternalApiHeaders(initHeaders?: HeadersInit): Promise<Headers> {
  const headers = new Headers(initHeaders);
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;

  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);
  if (operatorSession) {
    headers.set("x-otdzen-operator-email", operatorSession.email);
    headers.set("x-otdzen-operator-name", operatorSession.name);
    headers.set("x-otdzen-operator-role", operatorSession.role);
    return headers;
  }

  const buyerSession = await getBuyerSession(cookieStore.get(BUYER_SESSION_COOKIE)?.value);
  if (buyerSession) {
    headers.set("x-otdzen-buyer-id", String(buyerSession.id));
    headers.set("x-otdzen-buyer-email", buyerSession.email);
    headers.set("x-otdzen-buyer-name", buyerSession.legalName);
  }

  return headers;
}

export async function fetchApiJson<T>(path: string, init?: RequestInit): Promise<T | null> {
  const res = await fetch(getApiUrl(path), {
    ...init,
    cache: init?.cache ?? "no-store",
    headers: await getInternalApiHeaders(init?.headers),
  });

  if (!res.ok) {
    return null;
  }

  return (await res.json()) as T;
}
