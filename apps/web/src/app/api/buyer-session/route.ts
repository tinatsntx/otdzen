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

const COOKIE_MAX_AGE_SECONDS = 60 * 60 * 24 * 14;

function buildRedirectResponse(path: string): NextResponse {
  return new NextResponse(null, {
    status: 307,
    headers: {
      location: path,
    },
  });
}

function buildAccessRedirectPath(nextPath: string, error = false): string {
  const redirectUrl = new URL(`https://otdzen.app${BUYER_ACCESS_PATH}`);
  redirectUrl.searchParams.set("next", sanitizeBuyerNextPath(nextPath));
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

function toBuyerSession(payload: {
  id: number;
  email: string;
  legal_name?: string;
  legalName?: string;
  home_state?: string | null;
  homeState?: string | null;
}): BuyerSession | null {
  if (!payload.id || !payload.email) {
    return null;
  }

  const legalName = payload.legal_name ?? payload.legalName;
  if (!legalName) {
    return null;
  }

  const now = Math.floor(Date.now() / 1000);
  return {
    id: payload.id,
    email: payload.email.trim().toLowerCase(),
    legalName,
    homeState: payload.home_state ?? payload.homeState ?? null,
    iat: now,
    exp: now + COOKIE_MAX_AGE_SECONDS,
  };
}

async function loginAgainstBackend(email: string, password: string): Promise<BuyerSession | null> {
  const response = await fetch(new URL("/api/auth/login", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders({ "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify({ email, password }),
    cache: "no-store",
  });

  if (response.status === 401) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`Buyer login failed with status ${response.status}`);
  }

  return toBuyerSession((await response.json()) as {
    id: number;
    email: string;
    legal_name: string;
    home_state: string | null;
  });
}

async function registerAgainstBackend(formData: FormData): Promise<BuyerSession | null> {
  const payload = {
    email: `${formData.get("email") ?? ""}`.trim(),
    legal_name: `${formData.get("legal_name") ?? ""}`.trim(),
    password: `${formData.get("password") ?? ""}`,
    home_state: `${formData.get("home_state") ?? ""}`.trim(),
    phone: `${formData.get("phone") ?? ""}`.trim() || null,
  };

  const response = await fetch(new URL("/api/auth/register", getUpstreamBaseUrl()), {
    method: "POST",
    headers: getUpstreamHeaders({ "content-type": "application/json", accept: "application/json" }),
    body: JSON.stringify(payload),
    cache: "no-store",
  });

  if (response.status === 409) {
    return null;
  }
  if (!response.ok) {
    throw new Error(`Buyer registration failed with status ${response.status}`);
  }

  return toBuyerSession((await response.json()) as {
    id: number;
    email: string;
    legal_name: string;
    home_state: string | null;
  });
}

export async function POST(request: NextRequest) {
  const formData = await request.formData();
  const nextPath = sanitizeBuyerNextPath(`${formData.get("next") ?? DEFAULT_BUYER_APP_PATH}`);
  const intent = `${formData.get("intent") ?? "login"}`.trim().toLowerCase();

  let session: BuyerSession | null = null;
  try {
    if (intent === "register") {
      session = await registerAgainstBackend(formData);
    } else {
      session = await loginAgainstBackend(
        `${formData.get("email") ?? ""}`.trim(),
        `${formData.get("password") ?? ""}`,
      );
    }
  } catch (error) {
    console.error("Buyer auth failed:", error);
    session = null;
  }

  if (!session) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, true));
  }

  const response = buildRedirectResponse(nextPath);
  response.cookies.set({
    name: BUYER_SESSION_COOKIE,
    value: await createBuyerSessionToken(session),
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: COOKIE_MAX_AGE_SECONDS,
  });
  return response;
}

export async function DELETE(request: NextRequest) {
  const session = await getBuyerSession(request.cookies.get(BUYER_SESSION_COOKIE)?.value);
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
