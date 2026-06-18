import { NextRequest } from "next/server";
import { buildRedirectPreservingResponse, buildUpstreamHeaders, getUpstreamBaseUrl } from "@/lib/api-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest): Promise<Response> {
  const upstreamUrl = new URL("/api/auth/apple/start", getUpstreamBaseUrl());
  const upstreamHeaders = await buildUpstreamHeaders(request);
  const cookie = request.headers.get("cookie");
  if (cookie) {
    upstreamHeaders.set("cookie", cookie);
  }

  const upstreamRes = await fetch(upstreamUrl, {
    method: "GET",
    headers: upstreamHeaders,
    cache: "no-store",
    redirect: "manual",
  });

  return buildRedirectPreservingResponse(upstreamRes);
}
