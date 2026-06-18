import { NextRequest } from "next/server";
import { buildRedirectPreservingResponse, buildUpstreamHeaders, getUpstreamBaseUrl } from "@/lib/api-proxy";

export const dynamic = "force-dynamic";

async function proxyAppleCallback(request: NextRequest): Promise<Response> {
  const upstreamUrl = new URL("/api/auth/apple/callback", getUpstreamBaseUrl());
  upstreamUrl.search = request.nextUrl.search;

  const upstreamHeaders = await buildUpstreamHeaders(request);
  const cookie = request.headers.get("cookie");
  if (cookie) {
    upstreamHeaders.set("cookie", cookie);
  }

  const hasBody = !["GET", "HEAD"].includes(request.method);
  const upstreamRes = await fetch(upstreamUrl, {
    method: request.method,
    headers: upstreamHeaders,
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: "no-store",
    redirect: "manual",
  });

  return buildRedirectPreservingResponse(upstreamRes, await upstreamRes.arrayBuffer());
}

export async function GET(request: NextRequest): Promise<Response> {
  return proxyAppleCallback(request);
}

export async function POST(request: NextRequest): Promise<Response> {
  return proxyAppleCallback(request);
}
