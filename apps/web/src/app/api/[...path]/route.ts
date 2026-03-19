import { NextRequest } from "next/server";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";

export const dynamic = "force-dynamic";

const ALLOWED_POST_PROXY_PATHS = [
  /^vehicle-requests$/,
  /^vehicle-requests\/\d+\/search-area$/,
  /^conversations\/bootstrap$/,
  /^uploads$/,
  /^approvals\/\d+\/resolve$/,
  /^messages\/\d+\/send$/,
  /^conversations\/\d+\/send-next$/,
  /^admin\/messaging\/reprocess-inbound\/\d+$/,
  /^auth\/login$/,
  /^auth\/register$/,
  /^dealers$/,
  /^dealers\/\d+\/status$/,
  /^operator-users$/,
  /^operator-users\/\d+\/status$/,
  /^operator-users\/\d+\/rotate-password$/,
];
const ALLOWED_GET_PROXY_PATHS = [
  /^conversations\/\d+$/,
  /^admin\/messaging\/health$/,
  /^vehicle-catalog\/years$/,
  /^vehicle-catalog\/makes$/,
  /^vehicle-catalog\/models$/,
  /^vehicle-catalog\/trims$/,
  /^vehicle-catalog\/pricing-guidance$/,
];

function getUpstreamBaseUrl(): string {
  return process.env.OTDZEN_API_URL ?? process.env.NEXT_PUBLIC_OTDZEN_API_URL ?? "http://127.0.0.1:8000";
}

function isAllowedProxyPath(path: string[], method: string): boolean {
  const normalizedPath = path.join("/");
  const patterns = method === "GET" ? ALLOWED_GET_PROXY_PATHS : ALLOWED_POST_PROXY_PATHS;
  return patterns.some((pattern) => pattern.test(normalizedPath));
}

async function buildUpstreamHeaders(request: NextRequest): Promise<Headers> {
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  const accept = request.headers.get("accept");
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;

  if (contentType) {
    headers.set("content-type", contentType);
  }

  if (accept) {
    headers.set("accept", accept);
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
    return headers;
  }

  const buyerToken = request.cookies.get(BUYER_SESSION_COOKIE)?.value;
  const buyerSession = await getBuyerSession(buyerToken);
  if (buyerSession) {
    headers.set("x-otdzen-buyer-id", String(buyerSession.id));
    headers.set("x-otdzen-buyer-email", buyerSession.email);
    headers.set("x-otdzen-buyer-name", buyerSession.legalName);
  }

  return headers;
}

async function proxy(request: NextRequest, path: string[]): Promise<Response> {
  if (!["GET", "POST"].includes(request.method) || !isAllowedProxyPath(path, request.method)) {
    return Response.json({ detail: "Not found" }, { status: 404 });
  }

  const upstreamUrl = new URL(`/api/${path.join("/")}`, getUpstreamBaseUrl());
  upstreamUrl.search = request.nextUrl.search;

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const upstreamRes = await fetch(upstreamUrl, {
    method: request.method,
    headers: await buildUpstreamHeaders(request),
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: "no-store",
  });

  const responseHeaders = new Headers();
  const contentType = upstreamRes.headers.get("content-type");

  if (contentType) {
    responseHeaders.set("content-type", contentType);
  }
  for (const headerName of ["retry-after", "x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-window"]) {
    const headerValue = upstreamRes.headers.get(headerName);
    if (headerValue) {
      responseHeaders.set(headerName, headerValue);
    }
  }

  return new Response(hasBody || upstreamRes.body ? await upstreamRes.arrayBuffer() : null, {
    status: upstreamRes.status,
    headers: responseHeaders,
  });
}

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}

export async function POST(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}
