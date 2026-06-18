import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import {
  BUYER_ACCESS_PATH,
  BUYER_SESSION_COOKIE,
  isValidBuyerSession,
  sanitizeBuyerNextPath,
} from "@/lib/buyer-auth";
import {
  OPERATOR_ACCESS_PATH,
  OPERATOR_SESSION_COOKIE,
  isValidOperatorSession,
  sanitizeNextPath as sanitizeOperatorNextPath,
} from "@/lib/operator-auth";

function getPublicOrigin(request: NextRequest): string {
  const forwardedProto = request.headers.get("x-forwarded-proto") ?? "https";
  const forwardedHost = request.headers.get("x-forwarded-host") ?? request.headers.get("host");

  if (!forwardedHost) {
    return request.nextUrl.origin;
  }

  return `${forwardedProto}://${forwardedHost}`;
}

function isPublicPath(pathname: string): boolean {
  return (
    pathname === "/" ||
    pathname === BUYER_ACCESS_PATH ||
    pathname === OPERATOR_ACCESS_PATH ||
    pathname === "/compare" ||
    pathname.startsWith("/requests/") ||
    pathname === "/api/buyer-session" ||
    pathname === "/api/operator-session" ||
    pathname === "/api/auth/apple/start" ||
    pathname === "/api/auth/apple/callback" ||
    pathname.startsWith("/_next/") ||
    pathname === "/favicon.ico" ||
    pathname === "/robots.txt" ||
    pathname === "/sitemap.xml" ||
    pathname.startsWith("/images/") ||
    pathname.startsWith("/public/")
  );
}

function requiresAuthenticatedSession(pathname: string): boolean {
  return pathname.startsWith("/app") || pathname.startsWith("/api/");
}

function requiresOperatorSession(pathname: string): boolean {
  return pathname.startsWith("/app/admin");
}

export async function proxy(request: NextRequest) {
  const pathname = request.nextUrl.pathname;

  if (isPublicPath(pathname) || !requiresAuthenticatedSession(pathname)) {
    return NextResponse.next();
  }

  const buyerToken = request.cookies.get(BUYER_SESSION_COOKIE)?.value;
  const operatorToken = request.cookies.get(OPERATOR_SESSION_COOKIE)?.value;
  if ((await isValidBuyerSession(buyerToken)) || (await isValidOperatorSession(operatorToken))) {
    return NextResponse.next();
  }

  if (request.nextUrl.pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Unauthorized" }, { status: 401 });
  }

  if (requiresOperatorSession(request.nextUrl.pathname)) {
    const redirectUrl = new URL(OPERATOR_ACCESS_PATH, getPublicOrigin(request));
    const nextPath = sanitizeOperatorNextPath(
      `${request.nextUrl.pathname}${request.nextUrl.search || ""}`,
    );
    redirectUrl.searchParams.set("next", nextPath);
    return NextResponse.redirect(redirectUrl);
  }

  const redirectUrl = new URL(BUYER_ACCESS_PATH, getPublicOrigin(request));
  const nextPath = sanitizeBuyerNextPath(
    `${request.nextUrl.pathname}${request.nextUrl.search || ""}`,
  );
  redirectUrl.searchParams.set("next", nextPath);
  return NextResponse.redirect(redirectUrl);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|.*\\..*).*)"],
};
