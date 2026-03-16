import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import {
  OPERATOR_ACCESS_PATH,
  OPERATOR_SESSION_COOKIE,
  isOperatorAuthEnabled,
  isValidOperatorSession,
  sanitizeNextPath,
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
    pathname === OPERATOR_ACCESS_PATH ||
    pathname === "/compare" ||
    pathname.startsWith("/requests/") ||
    pathname === "/api/operator-session" ||
    pathname.startsWith("/_next/") ||
    pathname === "/favicon.ico" ||
    pathname === "/robots.txt" ||
    pathname === "/sitemap.xml" ||
    pathname.startsWith("/images/") ||
    pathname.startsWith("/public/")
  );
}

function requiresOperatorSession(pathname: string): boolean {
  return pathname.startsWith("/app") || pathname.startsWith("/api/");
}

export async function proxy(request: NextRequest) {
  const pathname = request.nextUrl.pathname;

  if (!isOperatorAuthEnabled() || isPublicPath(pathname) || !requiresOperatorSession(pathname)) {
    return NextResponse.next();
  }

  const token = request.cookies.get(OPERATOR_SESSION_COOKIE)?.value;
  if (await isValidOperatorSession(token)) {
    return NextResponse.next();
  }

  if (request.nextUrl.pathname.startsWith("/api/")) {
    return NextResponse.json({ detail: "Unauthorized" }, { status: 401 });
  }

  const redirectUrl = new URL(OPERATOR_ACCESS_PATH, getPublicOrigin(request));
  const nextPath = sanitizeNextPath(
    `${request.nextUrl.pathname}${request.nextUrl.search || ""}`,
  );
  redirectUrl.searchParams.set("next", nextPath);
  return NextResponse.redirect(redirectUrl);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|.*\\..*).*)"],
};
