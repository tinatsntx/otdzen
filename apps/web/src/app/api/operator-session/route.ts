import { NextRequest, NextResponse } from "next/server";
import {
  OPERATOR_SESSION_COOKIE,
  type OperatorSession,
  createLegacyOperatorSession,
  createOperatorSessionToken,
  getOperatorSession,
  isOperatorAuthEnabled,
  sanitizeNextPath,
  usesPasswordOperatorLogin,
} from "@/lib/operator-auth";

const COOKIE_MAX_AGE_SECONDS = 60 * 60 * 12;

function buildRedirectResponse(path: string): NextResponse {
  return new NextResponse(null, {
    status: 307,
    headers: {
      location: path,
    },
  });
}

function buildAccessRedirectPath(nextPath: string, error = false): string {
  const redirectUrl = new URL("https://otdzen.app/access");
  redirectUrl.searchParams.set("next", sanitizeNextPath(nextPath));
  if (error) {
    redirectUrl.searchParams.set("error", "1");
  }
  return `${redirectUrl.pathname}${redirectUrl.search}`;
}

function getUpstreamBaseUrl(): string {
  return process.env.OTDZEN_API_URL ?? process.env.NEXT_PUBLIC_OTDZEN_API_URL ?? "http://127.0.0.1:8000";
}

function getClientIp(request: NextRequest): string | null {
  const forwarded = request.headers.get("x-forwarded-for");
  return forwarded?.split(",")[0]?.trim() || request.headers.get("x-real-ip")?.trim() || null;
}

function getUpstreamHeaders(request: NextRequest, initHeaders?: HeadersInit): Headers {
  const headers = new Headers(initHeaders);
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;

  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  const clientIp = getClientIp(request);
  if (clientIp) {
    headers.set("x-forwarded-for", clientIp);
  }

  return headers;
}

class OperatorLoginBackendError extends Error {
  constructor(
    readonly status: number,
    readonly retryAfter: string | null,
  ) {
    super(`Backend operator login failed with status ${status}`);
  }
}

async function loginAgainstBackend(
  request: NextRequest,
  email: string,
  password: string,
): Promise<OperatorSession | null> {
  const response = await fetch(new URL("/api/operator-auth/login", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders(request, { "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify({ email, password }),
    cache: "no-store",
  });

  if (response.status === 401) {
    return null;
  }

  if (!response.ok) {
    throw new OperatorLoginBackendError(response.status, response.headers.get("retry-after"));
  }

  const session = (await response.json()) as Partial<OperatorSession>;
  if (!session.email || !session.name || !session.role || !session.sessionVersion) {
    return null;
  }

  const now = Math.floor(Date.now() / 1000);
  return {
    email: session.email,
    name: session.name,
    role: session.role,
    sessionVersion: session.sessionVersion,
    iat: now,
    exp: now + COOKIE_MAX_AGE_SECONDS,
  };
}

async function auditLogout(request: NextRequest, session: OperatorSession): Promise<void> {
  const headers = getUpstreamHeaders(request, { "content-type": "application/json", accept: "application/json" });
  headers.set("x-otdzen-operator-email", session.email);
  headers.set("x-otdzen-operator-name", session.name);
  headers.set("x-otdzen-operator-role", session.role);
  const token = request.cookies.get(OPERATOR_SESSION_COOKIE)?.value;
  if (token) {
    headers.set("x-otdzen-operator-token", token);
  }
  if (session.sessionVersion > 0) {
    headers.set("x-otdzen-operator-session-version", String(session.sessionVersion));
  }
  const response = await fetch(new URL("/api/operator-auth/logout", getUpstreamBaseUrl()), {
    method: "POST",
    headers,
    body: JSON.stringify({
      email: session.email,
      name: session.name,
      role: session.role,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Backend operator logout failed with status ${response.status}`);
  }
}

export async function POST(request: NextRequest) {
  // Render can expose an internal nextUrl host. Use the configured public
  // origin, and never derive login authority from forwarded host headers.
  let expectedOrigin = request.nextUrl.origin;
  try {
    const configuredUrl = process.env.OTDZEN_APP_URL || process.env.NEXT_PUBLIC_SITE_URL;
    if (configuredUrl) expectedOrigin = new URL(configuredUrl).origin;
  } catch {
    return NextResponse.json({ detail: "Operator authentication is temporarily unavailable" }, { status: 503 });
  }
  if (request.headers.get("origin") !== expectedOrigin || request.headers.get("sec-fetch-site") === "cross-site") {
    return NextResponse.json({ detail: "Invalid operator login origin" }, { status: 403 });
  }
  const formData = await request.formData();
  const nextPath = sanitizeNextPath(`${formData.get("next") ?? "/app"}`);

  if (!isOperatorAuthEnabled()) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, true));
  }

  if (usesPasswordOperatorLogin()) {
    const email = `${formData.get("email") ?? ""}`.trim();
    const password = `${formData.get("password") ?? ""}`;
    let session: OperatorSession | null = null;

    try {
      session = await loginAgainstBackend(request, email, password);
      if (!session) {
        return buildRedirectResponse(buildAccessRedirectPath(nextPath, true));
      }
    } catch (error) {
      console.error("Backend operator login failed closed:", error);
      const status = error instanceof OperatorLoginBackendError ? error.status : 503;
      const headers = new Headers();
      if (error instanceof OperatorLoginBackendError && error.retryAfter) {
        headers.set("Retry-After", error.retryAfter);
      }
      return NextResponse.json({ detail: "Operator authentication is temporarily unavailable" }, { status, headers });
    }

    if (!session) {
      return buildRedirectResponse(buildAccessRedirectPath(nextPath, true));
    }

    const response = buildRedirectResponse(nextPath);
    response.cookies.set({
      name: OPERATOR_SESSION_COOKIE,
      value: await createOperatorSessionToken(session),
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      path: "/",
      maxAge: COOKIE_MAX_AGE_SECONDS,
    });
    return response;
  }

  const suppliedPasscode = `${formData.get("passcode") ?? ""}`.trim();
  const configuredPasscode = process.env.OTDZEN_OPERATOR_PASSCODE?.trim() ?? "";
  if (!configuredPasscode || suppliedPasscode !== configuredPasscode) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, true));
  }

  const response = buildRedirectResponse(nextPath);
  response.cookies.set({
    name: OPERATOR_SESSION_COOKIE,
    value: await createOperatorSessionToken(createLegacyOperatorSession()),
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: COOKIE_MAX_AGE_SECONDS,
  });
  return response;
}

export async function DELETE(request: NextRequest) {
  const session = await getOperatorSession(request.cookies.get(OPERATOR_SESSION_COOKIE)?.value);
  if (session) {
    try {
      await auditLogout(request, session);
    } catch (error) {
      console.error("Failed to revoke operator session:", error);
      return NextResponse.json({ status: "revocation_failed" }, { status: 503 });
    }
  }

  const response = NextResponse.json({ status: "signed_out" });
  response.cookies.set({
    name: OPERATOR_SESSION_COOKIE,
    value: "",
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 0,
  });
  return response;
}
