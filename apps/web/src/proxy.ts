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

function isPublicPath(pathname: string, method: string): boolean {
  return (
    (pathname === "/api/public/deal-check-intent" && method === "POST") ||
    pathname === "/" ||
    pathname === BUYER_ACCESS_PATH ||
    pathname === OPERATOR_ACCESS_PATH ||
    pathname === "/compare" ||
    pathname.startsWith("/requests/") ||
    pathname === "/api/buyer-session" ||
    pathname === "/api/operator-session" ||
    pathname === "/api/launch-interest" ||
    pathname === "/api/public/notification-unsubscribe" ||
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
  const operatorOnlyPaths = ["/app/dealers", "/app/operators", "/app/voice"];
  return (
    pathname === "/app/admin" ||
    pathname.startsWith("/app/admin/") ||
    operatorOnlyPaths.some((path) => pathname === path || pathname.startsWith(`${path}/`))
  );
}

export async function proxy(request: NextRequest) {
  const pathname = request.nextUrl.pathname;

  if (isPublicPath(pathname, request.method) || !requiresAuthenticatedSession(pathname)) {
    return NextResponse.next();
  }

  const buyerToken = request.cookies.get(BUYER_SESSION_COOKIE)?.value;
  const operatorToken = request.cookies.get(OPERATOR_SESSION_COOKIE)?.value;
  const hasOperatorSession = await isValidOperatorSession(operatorToken);

  if (requiresOperatorSession(pathname)) {
    if (hasOperatorSession) {
      return NextResponse.next();
    }
    if (pathname.startsWith("/api/")) {
      return NextResponse.json({ detail: "Unauthorized" }, { status: 401 });
    }
    const redirectUrl = new URL(OPERATOR_ACCESS_PATH, getPublicOrigin(request));
    const nextPath = sanitizeOperatorNextPath(
      `${request.nextUrl.pathname}${request.nextUrl.search || ""}`,
    );
    redirectUrl.searchParams.set("next", nextPath);
    return NextResponse.redirect(redirectUrl);
  }

  if ((await isValidBuyerSession(buyerToken)) || hasOperatorSession) {
    return NextResponse.next();
  }

  if (pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Unauthorized" }, { status: 401 });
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
