import { NextRequest } from "next/server";
import { buildUpstreamHeaders, getUpstreamBaseUrl } from "@/lib/api-proxy";
import { MAX_REPORT_BODY_BYTES } from "@/lib/user-reports";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  if (process.env.OTDZEN_USER_REPORTS_ENABLED !== "true") return Response.json({ detail: "Not found" }, { status: 404 });
  // Render may reconstruct nextUrl with an internal host; trust the configured
  // public web origin rather than untrusted forwarded-host headers.
  let expectedOrigin = request.nextUrl.origin;
  try {
    if (process.env.OTDZEN_APP_URL) expectedOrigin = new URL(process.env.OTDZEN_APP_URL).origin;
  } catch {
    return Response.json({ detail: "Problem reporting is unavailable" }, { status: 503 });
  }
  if (request.headers.get("origin") !== expectedOrigin || request.headers.get("sec-fetch-site") === "cross-site") {
    return Response.json({ detail: "Invalid report origin" }, { status: 403 });
  }
  const headers = await buildUpstreamHeaders(request);
  if (!headers.has("x-otdzen-buyer-id") && !headers.has("authorization")) return Response.json({ detail: "Sign in to send a report" }, { status: 401 });
  headers.set("idempotency-key", request.headers.get("idempotency-key") ?? "");
  const reader = request.body?.getReader();
  if (!reader) return Response.json({ detail: "Report is required" }, { status: 422 });
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_REPORT_BODY_BYTES) {
        await reader.cancel();
        return Response.json({ detail: "Screenshot is too large" }, { status: 413 });
      }
      chunks.push(value);
    }
    const response = await fetch(new URL("/api/user-reports", getUpstreamBaseUrl()), {
      method: "POST", headers, body: Buffer.concat(chunks), cache: "no-store",
      signal: AbortSignal.timeout(25_000),
    });
    const responseHeaders = new Headers({ "content-type": "application/json", "cache-control": "no-store" });
    const retryAfter = response.headers.get("retry-after");
    if (retryAfter) responseHeaders.set("retry-after", retryAfter);
    return new Response(await response.arrayBuffer(), { status: response.status, headers: responseHeaders });
  } catch {
    return Response.json({ detail: { code: "delivery_pending", message: "Could not confirm delivery. Retry with this draft." } }, { status: 503 });
  } finally {
    reader.releaseLock();
  }
}
