import { NextRequest } from "next/server";
import { buildUpstreamHeaders, getUpstreamBaseUrl } from "@/lib/api-proxy";

export const dynamic = "force-dynamic";

const ALLOWED_POST_PROXY_PATHS = [
  /^public\/notification-unsubscribe$/,
  /^launch-interest$/,
  /^public\/quote-audit$/,
  /^public\/deal-check-intent$/,
  /^checkout-sessions$/,
  /^closing-audits\/\d+\/acknowledge$/,
  /^closing-audits\/\d+\/request-clarification$/,
  /^vehicle-requests$/,
  /^vehicle-requests\/\d+\/search-area$/,
  /^vehicle-requests\/\d+\/sourcing-jobs$/,
  /^vehicle-requests\/\d+\/closing-audits$/,
  /^vehicle-requests\/\d+\/autopilot-outreach-plan\/approve$/,
  /^vehicle-requests\/\d+\/autopilot-outreach-plan\/reject$/,
  /^vehicle-requests\/\d+\/autopilot-payment-gate\/checkout$/,
  /^vehicle-requests\/\d+\/request-autopilot$/,
  /^identity\/verification-session$/,
  /^buyer\/contact-methods\/phone$/,
  /^buyer\/sms-consent$/,
  /^zenguide\/sessions$/,
  /^zenguide\/sessions\/\d+\/messages$/,
  /^zenguide\/actions\/draft-dealer-message$/,
  /^zenguide\/actions\/explain-quote$/,
  /^zenguide\/actions\/recommend-counter$/,
  /^zenguide\/actions\/check-policy$/,
  /^inventory-snapshots\/\d+\/market-comparables$/,
  /^conversations\/bootstrap$/,
  /^conversations\/bootstrap-with-inventory-hook$/,
  /^uploads$/,
  /^approvals\/\d+\/resolve$/,
  /^approvals\/\d+\/approve$/,
  /^approvals\/\d+\/reject$/,
  /^messages\/\d+\/send$/,
  /^conversations\/\d+\/send-next$/,
  /^admin\/messaging\/reprocess-inbound\/\d+$/,
  /^admin\/automation-health\/recovery-plan$/,
  /^admin\/automation-health\/recovery-actions$/,
  /^admin\/autopilot-outreach-runs\/\d+\/cancel$/,
  /^admin\/autopilot-outreach-runs\/\d+\/revalidate$/,
  /^admin\/launch-interest\/\d+\/evidence-snapshots$/,
  /^admin\/launch-interest\/\d+\/release-candidate-bundles$/,
  /^admin\/voice\/calls$/,
  /^admin\/voice\/calls\/\d+\/cancel$/,
  /^pilot\/requests\/\d+\/eligibility$/,
  /^pilot\/requests\/\d+\/accept$/,
  /^pilot\/engagements\/\d+\/cancel$/,
  /^auth\/login$/,
  /^auth\/register$/,
  /^auth\/oidc\/authorize-url$/,
  /^auth\/oidc\/callback$/,
  /^dealers$/,
  /^dealers\/\d+\/status$/,
  /^contact-discovery\/dealers\/\d+\/run$/,
  /^contact-discovery\/\d+\/retry$/,
  /^contact-discovery\/\d+\/bootstrap-email$/,
  /^operator-users$/,
  /^operator-users\/\d+\/status$/,
  /^operator-users\/\d+\/rotate-password$/,
];
const ALLOWED_DELETE_PROXY_PATHS = [
  /^account$/,
  /^vehicle-requests\/\d+$/,
];
const ALLOWED_PATCH_PROXY_PATHS = [
  /^admin\/launch-interest\/\d+$/,
  /^vehicle-requests\/\d+$/,
];
const ALLOWED_GET_PROXY_PATHS = [
  /^user-reports\/[a-f0-9-]+\/screenshot$/,
  /^account\/export$/,
  /^public\/notification-unsubscribe$/,
  /^audit-events$/,
  /^artifacts\/[^/]+\/content$/,
  /^buyers$/,
  /^closing-audits\/\d+$/,
  /^conversations\/\d+$/,
  /^public\/quote-audit\/[^/]+$/,
  /^purchases\/\d+$/,
  /^pilot\/requests\/\d+$/,
  /^pilot\/engagements\/\d+$/,
  /^pilot\/engagements\/\d+\/report$/,
  /^pilot\/engagements\/\d+\/report\.pdf$/,
  /^checkout-sessions\/availability$/,
  /^checkout-sessions\/purchase$/,
  /^vehicle-requests\/\d+\/artifacts$/,
  /^vehicle-requests\/\d+\/closing-audits$/,
  /^vehicle-requests\/\d+\/price-plan$/,
  /^vehicle-requests\/\d+\/coverage$/,
  /^vehicle-requests\/\d+\/inventory-candidates$/,
  /^vehicle-requests\/\d+\/autopilot-activation$/,
  /^vehicle-requests\/\d+\/autopilot-payment-gate$/,
  /^identity\/status$/,
  /^vehicle-requests\/\d+\/autopilot-outreach-plan$/,
  /^vehicle-requests\/\d+\/autopilot-readiness$/,
  /^zenguide\/sessions\/\d+$/,
  /^contact-discovery\/\d+$/,
  /^contact-discovery\/\d+\/transcript$/,
  /^contact-discovery\/\d+\/artifacts$/,
  /^admin\/messaging\/health$/,
  /^admin\/automation-health$/,
  /^admin\/automation-health\/recovery-actions$/,
  /^admin\/autopilot-activations$/,
  /^admin\/autopilot-activations\/\d+$/,
  /^admin\/autopilot-activations\/\d+\/evidence-pack$/,
  /^admin\/autopilot-activations\/\d+\/execution-readiness$/,
  /^admin\/autopilot-activations\/\d+\/preflight-reports$/,
  /^admin\/autopilot-pre-live-runbook$/,
  /^admin\/autopilot-pre-live-release-candidate-snapshots$/,
  /^admin\/autopilot-pre-live-release-candidate-snapshots\/drift-check$/,
  /^admin\/autopilot-pre-live-release-candidate-snapshots\/\d+$/,
  /^admin\/autopilot-execution-providers$/,
  /^admin\/autopilot-execution-providers\/approval-checklist-validations$/,
  /^admin\/autopilot-execution-providers\/approval-evidence$/,
  /^admin\/autopilot-execution-providers\/approval-packets$/,
  /^admin\/autopilot-execution-providers\/approval-packets\/[^/]+$/,
  /^admin\/autopilot-execution-providers\/approval-packets\/[^/]+\/validation$/,
  /^admin\/autopilot-launch-eligibility$/,
  /^admin\/autopilot-outreach-runs$/,
  /^admin\/autopilot-outreach-runs\/\d+$/,
  /^admin\/autopilot-outreach-runs\/\d+\/evidence-pack$/,
  /^admin\/autopilot-outreach-runs\/\d+\/execution-readiness$/,
  /^admin\/autopilot-outreach-runs\/\d+\/final-outreach-readiness$/,
  /^admin\/autopilot-outreach-runs\/\d+\/dealer-target-set$/,
  /^admin\/autopilot-outreach-runs\/\d+\/noop-execution$/,
  /^admin\/autopilot-noop-execution-reports\/\d+$/,
  /^admin\/autopilot-dealer-target-sets\/\d+$/,
  /^admin\/autopilot-dealer-target-sets\/\d+\/target-envelopes$/,
  /^admin\/autopilot-target-envelope-sets\/\d+$/,
  /^admin\/launch-interest\/summary$/,
  /^admin\/launch-interest$/,
  /^admin\/launch-interest-evidence-snapshots$/,
  /^admin\/launch-interest-evidence-snapshots\/\d+$/,
  /^admin\/launch-interest-release-candidate-bundles$/,
  /^admin\/launch-interest-release-candidate-bundles\/\d+$/,
  /^admin\/autopilot\/quote-yield-summary$/,
  /^admin\/product-events\/summary$/,
  /^admin\/voice\/calls$/,
  /^admin\/voice\/calls\/\d+$/,
  /^vehicle-requests\/\d+\/automation-health$/,
  /^vehicle-catalog\/years$/,
  /^vehicle-catalog\/makes$/,
  /^vehicle-catalog\/models$/,
  /^vehicle-catalog\/trims$/,
  /^vehicle-catalog\/colors$/,
  /^vehicle-catalog\/pricing-guidance$/,
];

function isAllowedProxyPath(path: string[], method: string): boolean {
  const normalizedPath = path.join("/");
  const patterns =
    method === "GET"
      ? ALLOWED_GET_PROXY_PATHS
      : method === "DELETE"
        ? ALLOWED_DELETE_PROXY_PATHS
        : method === "PATCH"
          ? ALLOWED_PATCH_PROXY_PATHS
        : ALLOWED_POST_PROXY_PATHS;
  return patterns.some((pattern) => pattern.test(normalizedPath));
}

async function proxy(request: NextRequest, path: string[]): Promise<Response> {
  if (!["GET", "POST", "PATCH", "DELETE"].includes(request.method) || !isAllowedProxyPath(path, request.method)) {
    return Response.json({ detail: "Not found" }, { status: 404 });
  }

  if (request.method === "POST" && path.join("/") === "public/deal-check-intent") {
    return proxyDealCheckIntent(request);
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
  if (path[0] === "checkout-sessions" && path[1] === "purchase") {
    responseHeaders.set("cache-control", "private, no-store");
  }
  if (path[0] === "user-reports") {
    responseHeaders.set("cache-control", "private, no-store");
    responseHeaders.set("x-content-type-options", "nosniff");
    responseHeaders.set("content-security-policy", "default-src 'none'; sandbox");
  }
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

async function proxyDealCheckIntent(request: NextRequest): Promise<Response> {
  const contentType = request.headers.get("content-type");
  if (contentType?.split(";", 1)[0].trim().toLowerCase() !== "application/json" || !request.body) {
    return new Response(null, { status: 204 });
  }

  // Bound the body at the proxy as well as the API. No query, cookies,
  // referrer, authorization, user-agent, staff or buyer identity goes upstream.
  const body = new Uint8Array(4096);
  const reader = request.body.getReader();
  let length = 0;
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) break;
    if (length + chunk.value.byteLength > body.byteLength) {
      void reader.cancel().catch(() => {});
      return new Response(null, { status: 204 });
    }
    body.set(chunk.value, length);
    length += chunk.value.byteLength;
  }

  const headers = new Headers({ "content-type": "application/json" });
  // The API's existing trusted-proxy limiter uses this only as request context.
  const forwardedFor = request.headers.get("x-forwarded-for");
  if (forwardedFor) headers.set("x-forwarded-for", forwardedFor);

  try {
    const upstreamRes = await fetch(new URL("/api/public/deal-check-intent", getUpstreamBaseUrl()), {
      method: "POST",
      headers,
      body: body.slice(0, length),
      cache: "no-store",
    });
    void upstreamRes.body?.cancel().catch(() => {});
  } catch {
    // Intent delivery is best-effort; this response does not confirm recording.
  }
  return new Response(null, { status: 204 });
}

export async function GET(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}

export async function POST(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}

export async function PATCH(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}

export async function DELETE(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}
