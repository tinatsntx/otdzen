import { NextRequest, NextResponse } from "next/server";
import {
  BUYER_ACCESS_PATH,
  BUYER_SESSION_COOKIE,
  DEFAULT_BUYER_APP_PATH,
  createBuyerSessionToken,
  getBuyerSession,
  sanitizeBuyerNextPath,
  type BuyerSession,
} from "@/lib/buyer-auth";
import { guardBuyerAuthRequest, type BuyerAuthErrorCode } from "@/lib/buyer-auth-guard";

const COOKIE_MAX_AGE_SECONDS = 60 * 60 * 24 * 14;
const RATE_LIMITED = "rate_limited";
const RESET_COMPLETE = "reset_complete";
type BuyerAuthIntent = "login" | "register" | "reset" | "reset-confirm";
type BuyerAuthNoticeCode = "reset";

function buildRedirectResponse(path: string): NextResponse {
  return new NextResponse(null, {
    status: 307,
    headers: {
      location: path,
    },
  });
}

function buildAccessRedirectPath(
  nextPath: string,
  options: {
    errorCode?: BuyerAuthErrorCode;
    noticeCode?: BuyerAuthNoticeCode;
  } = {},
): string {
  const redirectUrl = new URL(`https://otdzen.app${BUYER_ACCESS_PATH}`);
  redirectUrl.searchParams.set("next", sanitizeBuyerNextPath(nextPath));
  if (options.errorCode) {
    redirectUrl.searchParams.set("error", options.errorCode);
  }
  if (options.noticeCode) {
    redirectUrl.searchParams.set("notice", options.noticeCode);
  }
  return `${redirectUrl.pathname}${redirectUrl.search}`;
}

function getUpstreamBaseUrl(): string {
  return process.env.OTDZEN_API_URL ?? process.env.NEXT_PUBLIC_OTDZEN_API_URL ?? "http://127.0.0.1:8000";
}

function truthyEnv(name: string, defaultValue: boolean): boolean {
  const value = process.env[name];
  if (value === undefined) {
    return defaultValue;
  }
  return ["1", "true", "yes", "on"].includes(value.trim().toLowerCase());
}

function isProductionRuntime(): boolean {
  return process.env.NODE_ENV === "production" || Boolean(process.env.RENDER);
}

function passwordAuthAllowed(): boolean {
  return truthyEnv("ALLOW_PASSWORD_AUTH", !isProductionRuntime());
}

function passwordSignupAllowed(): boolean {
  return truthyEnv("ALLOW_PASSWORD_SIGNUP", !isProductionRuntime());
}

function getClientIp(request: NextRequest): string {
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) {
    return forwarded.split(",")[0]?.trim() || "unknown";
  }

  return request.headers.get("x-real-ip")?.trim() || "unknown";
}

function getUpstreamHeaders(request: NextRequest, initHeaders?: HeadersInit): Headers {
  const headers = new Headers(initHeaders);
  const internalKey = process.env.OTDZEN_API_INTERNAL_KEY;
  if (internalKey) {
    headers.set("x-otdzen-internal-key", internalKey);
  }

  const clientIp = getClientIp(request);
  if (clientIp !== "unknown") {
    headers.set("x-forwarded-for", clientIp);
  }

  const userAgent = request.headers.get("user-agent");
  if (userAgent) {
    headers.set("user-agent", userAgent);
  }

  return headers;
}

function toBuyerSession(payload: {
  id: number;
  email: string;
  legal_name?: string;
  legalName?: string;
  home_state?: string | null;
  homeState?: string | null;
  session_version?: number;
  sessionVersion?: number;
}): BuyerSession | null {
  if (!payload.id || !payload.email) {
    return null;
  }

  const legalName = payload.legal_name ?? payload.legalName;
  const sessionVersion = payload.session_version ?? payload.sessionVersion;
  if (!legalName || !sessionVersion || sessionVersion <= 0) {
    return null;
  }

  const now = Math.floor(Date.now() / 1000);
  return {
    id: payload.id,
    email: payload.email.trim().toLowerCase(),
    legalName,
    homeState: payload.home_state ?? payload.homeState ?? null,
    sessionVersion,
    iat: now,
    exp: now + COOKIE_MAX_AGE_SECONDS,
  };
}

async function loginAgainstBackend(
  request: NextRequest,
  email: string,
  password: string,
): Promise<BuyerSession | typeof RATE_LIMITED | null> {
  const response = await fetch(new URL("/api/auth/login", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders(request, { "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify({ email, password }),
    cache: "no-store",
  });

  if (response.status === 401) {
    return null;
  }
  if (response.status === 429) {
    return RATE_LIMITED;
  }
  if (!response.ok) {
    throw new Error(`Buyer login failed with status ${response.status}`);
  }

  return toBuyerSession((await response.json()) as {
    id: number;
    email: string;
    legal_name: string;
    home_state: string | null;
    session_version: number;
  });
}

async function registerAgainstBackend(
  request: NextRequest,
  formData: FormData,
): Promise<BuyerSession | typeof RATE_LIMITED | null> {
  const payload = {
    email: `${formData.get("email") ?? ""}`.trim(),
    legal_name: `${formData.get("legal_name") ?? ""}`.trim(),
    password: `${formData.get("password") ?? ""}`,
    home_state: `${formData.get("home_state") ?? ""}`.trim(),
    phone: `${formData.get("phone") ?? ""}`.trim() || null,
    sms_opt_in: formData.get("sms_opt_in") === "true",
    sms_opt_in_text_version: `${formData.get("sms_opt_in_text_version") ?? ""}`.trim() || null,
    sms_opt_in_source_path:
      `${formData.get("sms_opt_in_source_path") ?? ""}`.trim() ||
      sanitizeSmsConsentSourcePath(request.headers.get("referer")),
  };

  const response = await fetch(new URL("/api/auth/register", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders(request, { "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify(payload),
    cache: "no-store",
  });

  if (response.status === 409) {
    return null;
  }
  if (response.status === 429) {
    return RATE_LIMITED;
  }
  if (!response.ok) {
    throw new Error(`Buyer registration failed with status ${response.status}`);
  }

  return toBuyerSession((await response.json()) as {
    id: number;
    email: string;
    legal_name: string;
    home_state: string | null;
    session_version: number;
  });
}

async function resetPasswordAgainstBackend(
  request: NextRequest,
  formData: FormData,
): Promise<typeof RESET_COMPLETE | typeof RATE_LIMITED | null> {
  const response = await fetch(new URL("/api/auth/reset-password", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders(request, { "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify({ email: `${formData.get("email") ?? ""}`.trim() }),
    cache: "no-store",
  });

  if (response.status === 429) {
    return RATE_LIMITED;
  }
  if (!response.ok) {
    throw new Error(`Buyer password reset request failed with status ${response.status}`);
  }

  return RESET_COMPLETE;
}

async function confirmPasswordResetAgainstBackend(
  request: NextRequest,
  formData: FormData,
): Promise<BuyerSession | typeof RATE_LIMITED | null> {
  const response = await fetch(new URL("/api/auth/reset-password/confirm", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders(request, { "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify({
      token: `${formData.get("token") ?? ""}`.trim(),
      password: `${formData.get("password") ?? ""}`,
    }),
    cache: "no-store",
  });

  if (response.status === 400 || response.status === 401) {
    return null;
  }
  if (response.status === 429) {
    return RATE_LIMITED;
  }
  if (!response.ok) {
    throw new Error(`Buyer password reset confirmation failed with status ${response.status}`);
  }

  return toBuyerSession((await response.json()) as {
    id: number;
    email: string;
    legal_name: string;
    home_state: string | null;
    session_version: number;
  });
}

async function revokeBuyerSessionAgainstBackend(
  request: NextRequest,
  token: string,
): Promise<void> {
  const headers = getUpstreamHeaders(request, { accept: "application/json" });
  headers.set("cookie", `${BUYER_SESSION_COOKIE}=${token}`);
  const response = await fetch(new URL("/api/auth/logout", getUpstreamBaseUrl()), {
    method: "POST",
    headers,
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Buyer logout failed with status ${response.status}`);
  }
}

function sanitizeSmsConsentSourcePath(value: string | null): string | null {
  if (!value) {
    return null;
  }

  try {
    const parsed = new URL(value, "https://otdzen.app");
    if (!["http:", "https:"].includes(parsed.protocol)) {
      return null;
    }
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return value.startsWith("/") ? value.slice(0, 512) : null;
  }
}

export async function GET(request: NextRequest) {
  const session = await getBuyerSession(request.cookies.get(BUYER_SESSION_COOKIE)?.value);
  if (!session) {
    return NextResponse.json({ buyer: null });
  }

  return NextResponse.json({
    buyer: {
      id: session.id,
      email: session.email,
      legalName: session.legalName,
      homeState: session.homeState,
    },
  });
}

export async function POST(request: NextRequest) {
  const formData = await request.formData();
  const nextPath = sanitizeBuyerNextPath(`${formData.get("next") ?? DEFAULT_BUYER_APP_PATH}`);
  const rawIntent = `${formData.get("intent") ?? "login"}`.trim().toLowerCase();
  const intent: BuyerAuthIntent =
    rawIntent === "register"
      ? "register"
      : rawIntent === "reset"
        ? "reset"
        : rawIntent === "reset-confirm"
          ? "reset-confirm"
          : "login";

  if (intent === "register" && !passwordSignupAllowed()) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, { errorCode: "invalid" }));
  }
  if ((intent === "login" || intent === "reset" || intent === "reset-confirm") && !passwordAuthAllowed()) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, { errorCode: "invalid" }));
  }

  const guardResult = await guardBuyerAuthRequest(request, formData, intent);
  if (!guardResult.allowed) {
    const response = buildRedirectResponse(buildAccessRedirectPath(nextPath, { errorCode: guardResult.error }));
    if (guardResult.retryAfterSeconds) {
      response.headers.set("Retry-After", String(guardResult.retryAfterSeconds));
    }
    return response;
  }

  let result: BuyerSession | typeof RATE_LIMITED | typeof RESET_COMPLETE | null = null;
  try {
    if (intent === "register") {
      result = await registerAgainstBackend(request, formData);
    } else if (intent === "reset") {
      result = await resetPasswordAgainstBackend(request, formData);
    } else if (intent === "reset-confirm") {
      result = await confirmPasswordResetAgainstBackend(request, formData);
    } else {
      result = await loginAgainstBackend(
        request,
        `${formData.get("email") ?? ""}`.trim(),
        `${formData.get("password") ?? ""}`,
      );
    }
  } catch (error) {
    console.error("Buyer auth failed:", error);
    result = null;
  }

  if (result === RATE_LIMITED) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, { errorCode: "rate" }));
  }

  if (result === RESET_COMPLETE) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, { noticeCode: "reset" }));
  }

  if (!result) {
    return buildRedirectResponse(
      buildAccessRedirectPath(nextPath, {
        errorCode: intent === "reset" || intent === "reset-confirm" ? "recovery" : "invalid",
      }),
    );
  }

  const response = buildRedirectResponse(nextPath);
  response.cookies.set({
    name: BUYER_SESSION_COOKIE,
    value: await createBuyerSessionToken(result),
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: COOKIE_MAX_AGE_SECONDS,
  });
  return response;
}

export async function DELETE(request: NextRequest) {
  const token = request.cookies.get(BUYER_SESSION_COOKIE)?.value;
  const session = await getBuyerSession(token);
  if (session && token) {
    try {
      await revokeBuyerSessionAgainstBackend(request, token);
    } catch (error) {
      console.error("Buyer logout revocation failed:", error);
      return NextResponse.json({ status: "revocation_failed" }, { status: 503 });
    }
  }
  const response = NextResponse.json({ status: "signed_out", buyerId: session?.id ?? null });
  response.cookies.set({
    name: BUYER_SESSION_COOKIE,
    value: "",
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 0,
  });
  return response;
}
