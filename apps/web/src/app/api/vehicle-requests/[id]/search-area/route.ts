import { NextRequest } from "next/server";
import { getUpstreamBaseUrl, proxyToUpstream } from "@/lib/api-proxy";

export const dynamic = "force-dynamic";

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const { id } = await context.params;
  const upstreamUrl = new URL(`/api/vehicle-requests/${id}/search-area`, getUpstreamBaseUrl());
  upstreamUrl.search = request.nextUrl.search;
  return proxyToUpstream(request, upstreamUrl);
}
