import "server-only";

import { NextRequest } from "next/server";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";

export function getUpstreamBaseUrl(): string {
  return process.env.OTDZEN_API_URL ?? process.env.NEXT_PUBLIC_OTDZEN_API_URL ?? "http://127.0.0.1:8000";
}

export async function buildUpstreamHeaders(request: NextRequest): Promise<Headers> {
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  const accept = request.headers.get("accept");
  const authorization = request.headers.get("authorization");
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;

  if (contentType) {
    headers.set("content-type", contentType);
  }

  if (accept) {
    headers.set("accept", accept);
  }

  if (authorization?.trim().toLowerCase().startsWith("bearer ")) {
    headers.set("authorization", authorization);
  }

  const forwardedFor = request.headers.get("x-forwarded-for");
  if (forwardedFor) {
    headers.set("x-forwarded-for", forwardedFor);
  }

  const userAgent = request.headers.get("user-agent");
  if (userAgent) {
    headers.set("user-agent", userAgent);
  }

  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  const operatorToken = request.cookies.get(OPERATOR_SESSION_COOKIE)?.value;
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
    return headers;
  }

  const buyerToken = request.cookies.get(BUYER_SESSION_COOKIE)?.value;
  const buyerSession = await getBuyerSession(buyerToken);
  if (buyerSession) {
    headers.set("x-otdzen-buyer-id", String(buyerSession.id));
    headers.set("x-otdzen-buyer-email", buyerSession.email);
    headers.set("x-otdzen-buyer-name", buyerSession.legalName);
    headers.set("x-otdzen-buyer-session-version", String(buyerSession.sessionVersion));
  }

  return headers;
}

export async function proxyToUpstream(request: NextRequest, upstreamUrl: URL): Promise<Response> {
  const hasBody = !["GET", "HEAD"].includes(request.method);
  const upstreamRes = await fetch(upstreamUrl, {
    method: request.method,
    headers: await buildUpstreamHeaders(request),
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: "no-store",
  });

  const responseHeaders = new Headers();
  const contentType = upstreamRes.headers.get("content-type");
  responseHeaders.set("cache-control", "no-store");
  const disposition = upstreamRes.headers.get("content-disposition");
  if (disposition) responseHeaders.set("content-disposition", disposition);

  if (contentType) {
    responseHeaders.set("content-type", contentType);
  }

  for (const headerName of ["retry-after", "x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-window"]) {
    const headerValue = upstreamRes.headers.get(headerName);
    if (headerValue) {
      responseHeaders.set(headerName, headerValue);
    }
  }

  return new Response(await upstreamRes.arrayBuffer(), {
    status: upstreamRes.status,
    headers: responseHeaders,
  });
}

export function buildRedirectPreservingResponse(upstreamRes: Response, body: ArrayBuffer | null = null): Response {
  const responseHeaders = new Headers();

  for (const headerName of [
    "content-type",
    "location",
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-window",
  ]) {
    const headerValue = upstreamRes.headers.get(headerName);
    if (headerValue) {
      responseHeaders.set(headerName, headerValue);
    }
  }

  const getSetCookie = (upstreamRes.headers as Headers & { getSetCookie?: () => string[] }).getSetCookie;
  const setCookies = typeof getSetCookie === "function" ? getSetCookie.call(upstreamRes.headers) : [];
  if (setCookies.length > 0) {
    for (const setCookie of setCookies) {
      responseHeaders.append("set-cookie", setCookie);
    }
  } else {
    const setCookie = upstreamRes.headers.get("set-cookie");
    if (setCookie) {
      responseHeaders.append("set-cookie", setCookie);
    }
  }

  return new Response(body, {
    status: upstreamRes.status,
    headers: responseHeaders,
  });
}
