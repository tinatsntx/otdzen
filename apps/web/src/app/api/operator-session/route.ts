import { NextRequest, NextResponse } from "next/server";
import {
  OPERATOR_SESSION_COOKIE,
  type OperatorSession,
  authenticateOperatorUser,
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

function getUpstreamHeaders(initHeaders?: HeadersInit): Headers {
  const headers = new Headers(initHeaders);
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;

  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  return headers;
}

async function loginAgainstBackend(email: string, password: string): Promise<OperatorSession | null> {
  const response = await fetch(new URL("/api/operator-auth/login", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders({ "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify({ email, password }),
    cache: "no-store",
  });

  if (response.status === 401) {
    return null;
  }

  if (!response.ok) {
    throw new Error(`Backend operator login failed with status ${response.status}`);
  }

  const session = (await response.json()) as Partial<OperatorSession>;
  if (!session.email || !session.name || !session.role) {
    return null;
  }

  const now = Math.floor(Date.now() / 1000);
  return {
    email: session.email,
    name: session.name,
    role: session.role,
    iat: now,
    exp: now + COOKIE_MAX_AGE_SECONDS,
  };
}

async function auditLogout(session: OperatorSession): Promise<void> {
  await fetch(new URL("/api/operator-auth/logout", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders({ "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify({
      email: session.email,
      name: session.name,
      role: session.role,
    }),
    cache: "no-store",
  });
}

export async function POST(request: NextRequest) {
  const formData = await request.formData();
  const nextPath = sanitizeNextPath(`${formData.get("next") ?? "/app"}`);

  if (!isOperatorAuthEnabled()) {
    return buildRedirectResponse(nextPath);
  }

  if (usesPasswordOperatorLogin()) {
    const email = `${formData.get("email") ?? ""}`.trim();
    const password = `${formData.get("password") ?? ""}`;
    let session: OperatorSession | null = null;

    try {
      session = await loginAgainstBackend(email, password);
      if (!session) {
        return buildRedirectResponse(buildAccessRedirectPath(nextPath, true));
      }
    } catch (error) {
      console.error("Backend operator login failed, falling back to local verification:", error);
      session = await authenticateOperatorUser(email, password);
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
      await auditLogout(session);
    } catch (error) {
      console.error("Failed to audit operator logout:", error);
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
