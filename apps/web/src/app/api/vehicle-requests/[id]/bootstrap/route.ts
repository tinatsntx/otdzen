import { NextRequest } from "next/server";
import { getUpstreamBaseUrl, proxyToUpstream } from "@/lib/api-proxy";

export const dynamic = "force-dynamic";

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const { id } = await context.params;
  const upstreamUrl = new URL("/api/conversations/bootstrap", getUpstreamBaseUrl());
  upstreamUrl.searchParams.set("request_id", id);
  return proxyToUpstream(request, upstreamUrl);
}
