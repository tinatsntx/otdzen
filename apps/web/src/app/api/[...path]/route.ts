import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const ALLOWED_PROXY_PATHS = [
  /^vehicle-requests$/,
  /^approvals\/\d+\/resolve$/,
  /^messages\/\d+\/send$/,
];

function getUpstreamBaseUrl(): string {
  return process.env.OTDZEN_API_URL ?? process.env.NEXT_PUBLIC_OTDZEN_API_URL ?? "http://127.0.0.1:8000";
}

function isAllowedProxyPath(path: string[]): boolean {
  const normalizedPath = path.join("/");
  return ALLOWED_PROXY_PATHS.some((pattern) => pattern.test(normalizedPath));
}

function buildUpstreamHeaders(request: NextRequest): Headers {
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

  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  return headers;
}

async function proxy(request: NextRequest, path: string[]): Promise<Response> {
  if (request.method !== "POST" || !isAllowedProxyPath(path)) {
    return Response.json({ detail: "Not found" }, { status: 404 });
  }

  const upstreamUrl = new URL(`/api/${path.join("/")}`, getUpstreamBaseUrl());
  upstreamUrl.search = request.nextUrl.search;

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const upstreamRes = await fetch(upstreamUrl, {
    method: request.method,
    headers: buildUpstreamHeaders(request),
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: "no-store",
  });

  const responseHeaders = new Headers();
  const contentType = upstreamRes.headers.get("content-type");

  if (contentType) {
    responseHeaders.set("content-type", contentType);
  }

  return new Response(hasBody || upstreamRes.body ? await upstreamRes.arrayBuffer() : null, {
    status: upstreamRes.status,
    headers: responseHeaders,
  });
}

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return Response.json({ detail: `GET not allowed for /api/${path.join("/")}` }, { status: 405 });
}

export async function POST(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}
