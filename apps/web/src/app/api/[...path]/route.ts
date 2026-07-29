import { NextRequest } from "next/server";
import { buildUpstreamHeaders, getUpstreamBaseUrl } from "@/lib/api-proxy";

export const dynamic = "force-dynamic";

const ALLOWED_POST_PROXY_PATHS = [
  /^launch-interest$/,
  /^public\/quote-audit$/,
  /^checkout-sessions$/,
  /^closing-audits\/\d+\/acknowledge$/,
  /^closing-audits\/\d+\/request-clarification$/,
  /^vehicle-requests$/,
  /^vehicle-requests\/\d+\/search-area$/,
  /^vehicle-requests\/\d+\/sourcing-jobs$/,
  /^vehicle-requests\/\d+\/closing-audits$/,
  /^vehicle-requests\/\d+\/autopilot-authorization\/approve$/,
  /^vehicle-requests\/\d+\/autopilot-authorization\/reject$/,
  /^vehicle-requests\/\d+\/autopilot-target-set-review\/approve$/,
  /^vehicle-requests\/\d+\/autopilot-target-set-review\/reject$/,
  /^vehicle-requests\/\d+\/autopilot-target-envelope-review\/approve$/,
  /^vehicle-requests\/\d+\/autopilot-target-envelope-review\/reject$/,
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
  /^admin\/autopilot-activations\/\d+\/request-buyer-authorization$/,
  /^admin\/autopilot-activations\/\d+\/run-final-preflight$/,
  /^admin\/autopilot-activations\/\d+\/stage-outreach-run$/,
  /^admin\/autopilot-activations\/\d+\/prepare-kickoff-draft$/,
  /^admin\/autopilot-activations\/\d+\/prepare-kickoff-plan$/,
  /^admin\/autopilot-execution-providers\/approval-evidence$/,
  /^admin\/autopilot-execution-providers\/validate$/,
  /^admin\/autopilot-pre-live-release-candidate-snapshots$/,
  /^admin\/autopilot-launch-eligibility\/evaluate$/,
  // Autopilot admin proxy entries are pre-outreach only. Do not add launch,
  // send, execute, deliver, webform, SMS, voice, live-chat, or contact-discovery
  // paths here without a separate policy-gated live-outreach implementation.
  /^admin\/autopilot-outreach-runs\/\d+\/dealer-target-set\/build$/,
  /^admin\/autopilot-outreach-runs\/\d+\/noop-execution\/run$/,
  /^admin\/autopilot-outreach-runs\/\d+\/live-execution\/run$/,
  /^admin\/autopilot-dealer-target-sets\/\d+\/request-buyer-review$/,
  /^admin\/autopilot-dealer-target-sets\/\d+\/target-envelopes\/prepare$/,
  /^admin\/autopilot-target-envelope-sets\/\d+\/request-buyer-review$/,
  /^admin\/autopilot-outreach-runs\/\d+\/cancel$/,
  /^admin\/autopilot-outreach-runs\/\d+\/expire$/,
  /^admin\/autopilot-outreach-runs\/\d+\/revalidate$/,
  /^admin\/launch-interest\/\d+\/evidence-snapshots$/,
  /^admin\/launch-interest\/\d+\/release-candidate-bundles$/,
  /^admin\/voice\/calls$/,
  /^admin\/voice\/calls\/\d+\/cancel$/,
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
  /^vehicle-requests\/\d+$/,
];
const ALLOWED_PATCH_PROXY_PATHS = [
  /^admin\/launch-interest\/\d+$/,
  /^vehicle-requests\/\d+$/,
];
const ALLOWED_GET_PROXY_PATHS = [
  /^audit-events$/,
  /^artifacts\/[^/]+\/content$/,
  /^buyers$/,
  /^closing-audits\/\d+$/,
  /^conversations\/\d+$/,
  /^public\/quote-audit\/[^/]+$/,
  /^purchases\/\d+$/,
  /^vehicle-requests\/\d+\/artifacts$/,
  /^vehicle-requests\/\d+\/closing-audits$/,
  /^vehicle-requests\/\d+\/price-plan$/,
  /^vehicle-requests\/\d+\/coverage$/,
  /^vehicle-requests\/\d+\/inventory-candidates$/,
  /^vehicle-requests\/\d+\/autopilot-activation$/,
  /^vehicle-requests\/\d+\/autopilot-authorization$/,
  /^vehicle-requests\/\d+\/autopilot-payment-gate$/,
  /^identity\/status$/,
  /^vehicle-requests\/\d+\/autopilot-target-set-review$/,
  /^vehicle-requests\/\d+\/autopilot-target-envelope-review$/,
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

export async function PATCH(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}

export async function DELETE(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  return proxy(request, path);
}
