interface Fetcher {
  fetch(input: Request): Promise<Response>;
}

interface D1PreparedStatement {
  bind(...values: unknown[]): D1PreparedStatement;
  run(): Promise<unknown>;
}

interface D1Database {
  prepare(query: string): D1PreparedStatement;
}

interface Env {
  ASSETS: Fetcher;
  DB: D1Database;
}

interface AccessPayload {
  firstName?: unknown;
  email?: unknown;
  zip?: unknown;
  shoppingTimeframe?: unknown;
  referralSource?: unknown;
  consentAcceptedAt?: unknown;
  consentVersion?: unknown;
  companyWebsite?: unknown;
  formStartedAt?: unknown;
}

const CONSENT_VERSION =
  "I agree to receive email about the OTDZEN launch. I can unsubscribe at any time.";

const SHOPPING_TIMEFRAMES = new Set([
  "Within 30 days",
  "1–3 months",
  "3–6 months",
  "More than 6 months",
  "Just researching",
]);

const REFERRAL_SOURCES = new Set([
  "Search engine",
  "Social media",
  "Friend or family",
  "Online forum or community",
  "News article or newsletter",
  "Other",
]);

const PATH_REDIRECTS = new Map<string, { destination: string; status: 301 | 302 }>([
  ["/sample-teardown", { destination: "/teardown", status: 301 }],
  ["/out-the-door-price-calculator", { destination: "/calculator", status: 301 }],
  ["/audit", { destination: "/teardown", status: 302 }],
]);

const SECURITY_HEADERS = {
  "Content-Security-Policy":
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains; preload",
  "X-Content-Type-Options": "nosniff",
} as const;

function withSecurityHeaders(response: Response): Response {
  const headers = new Headers(response.headers);
  for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
    headers.set(name, value);
  }
  return new Response(response.body, {
    headers,
    status: response.status,
    statusText: response.statusText,
  });
}

function json(data: unknown, status = 200): Response {
  return withSecurityHeaders(
    Response.json(data, {
      status,
      headers: {
        "Cache-Control": "no-store",
      },
    }),
  );
}

function normalizedText(value: unknown, maxLength: number): string | null {
  if (typeof value !== "string") return null;
  const normalized = value.trim();
  if (!normalized || normalized.length > maxLength) return null;
  return normalized;
}

function isIsoDate(value: string): boolean {
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) && new Date(parsed).toISOString() === value;
}

function isEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(value);
}

function isAssetPath(pathname: string): boolean {
  return /\.[a-z0-9]+$/i.test(pathname);
}

async function serveAsset(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const cleanPath = url.pathname.replace(/\/+$/, "") || "/";
  const assetPath =
    cleanPath === "/"
      ? "/index.html"
      : isAssetPath(cleanPath)
        ? cleanPath
        : `${cleanPath}/index.html`;

  const assetUrl = new URL(assetPath, request.url);
  const assetRequest = new Request(assetUrl, {
    headers: request.headers,
    method: request.method,
  });
  const response = await env.ASSETS.fetch(assetRequest);

  if (response.status !== 404) {
    return withSecurityHeaders(response);
  }

  const notFound = await env.ASSETS.fetch(
    new Request(new URL("/404.html", request.url), {
      headers: request.headers,
      method: request.method,
    }),
  );
  return withSecurityHeaders(
    new Response(request.method === "HEAD" ? null : notFound.body, {
      headers: notFound.headers,
      status: 404,
      statusText: "Not Found",
    }),
  );
}

async function handleAccessSubmission(request: Request, env: Env): Promise<Response> {
  const contentLength = Number(request.headers.get("content-length") || "0");
  if (contentLength > 12_000) {
    return json({ ok: false, error: "invalid_request" }, 413);
  }

  let payload: AccessPayload;
  try {
    payload = (await request.json()) as AccessPayload;
  } catch {
    return json({ ok: false, error: "invalid_request" }, 400);
  }

  const firstName = normalizedText(payload.firstName, 40);
  const email = normalizedText(payload.email, 254)?.toLowerCase() ?? null;
  const zip = normalizedText(payload.zip, 5);
  const shoppingTimeframe = normalizedText(payload.shoppingTimeframe, 40);
  const referralSource = normalizedText(payload.referralSource, 60);
  const consentAcceptedAt = normalizedText(payload.consentAcceptedAt, 40);
  const consentVersion = normalizedText(payload.consentVersion, 160);
  const companyWebsite =
    typeof payload.companyWebsite === "string" ? payload.companyWebsite.trim() : "";
  const formStartedAt =
    typeof payload.formStartedAt === "number" && Number.isFinite(payload.formStartedAt)
      ? payload.formStartedAt
      : null;

  const now = Date.now();
  const elapsed = formStartedAt === null ? null : now - formStartedAt;
  if (companyWebsite || elapsed === null || elapsed < 3_000 || elapsed > 3_600_000) {
    return json({ ok: true, suppressed: true });
  }

  if (
    !firstName ||
    !email ||
    !isEmail(email) ||
    !zip ||
    !/^\d{5}$/.test(zip) ||
    !shoppingTimeframe ||
    !SHOPPING_TIMEFRAMES.has(shoppingTimeframe) ||
    !referralSource ||
    !REFERRAL_SOURCES.has(referralSource) ||
    !consentAcceptedAt ||
    !isIsoDate(consentAcceptedAt) ||
    consentVersion !== CONSENT_VERSION
  ) {
    return json({ ok: false, error: "validation_error" }, 400);
  }

  const submittedAt = new Date(now).toISOString();
  try {
    await env.DB.prepare(
      `INSERT INTO founding_access_submissions (
        first_name,
        email,
        zip,
        shopping_timeframe,
        referral_source,
        consent_accepted_at,
        consent_version,
        submitted_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
    )
      .bind(
        firstName,
        email,
        zip,
        shoppingTimeframe,
        referralSource,
        consentAcceptedAt,
        consentVersion,
        submittedAt,
      )
      .run();
  } catch {
    return json({ ok: false, error: "storage_error" }, 503);
  }

  return json({ ok: true, email }, 201);
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    const pathname = url.pathname.replace(/\/+$/, "") || "/";

    if (url.hostname === "www.otdzen.com") {
      const destination = new URL(request.url);
      destination.hostname = "otdzen.com";
      return withSecurityHeaders(Response.redirect(destination, 301));
    }

    const redirect = PATH_REDIRECTS.get(pathname);
    if (redirect) {
      const destination = new URL(redirect.destination, request.url);
      destination.search = url.search;
      return withSecurityHeaders(Response.redirect(destination, redirect.status));
    }

    if (pathname === "/api/founding-access") {
      if (request.method !== "POST") {
        return json({ ok: false, error: "method_not_allowed" }, 405);
      }
      return handleAccessSubmission(request, env);
    }

    if (request.method !== "GET" && request.method !== "HEAD") {
      return json({ ok: false, error: "method_not_allowed" }, 405);
    }

    return serveAsset(request, env);
  },
};
