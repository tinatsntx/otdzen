import { NextRequest, NextResponse } from "next/server";
import {
  OPERATOR_SESSION_COOKIE,
  getExpectedOperatorSessionToken,
  isOperatorAuthEnabled,
  sanitizeNextPath,
} from "@/lib/operator-auth";

const COOKIE_MAX_AGE_SECONDS = 60 * 60 * 12;

function buildAccessRedirect(request: NextRequest, nextPath: string, error = false): URL {
  const redirectUrl = new URL("/access", request.url);
  redirectUrl.searchParams.set("next", sanitizeNextPath(nextPath));
  if (error) {
    redirectUrl.searchParams.set("error", "1");
  }
  return redirectUrl;
}

export async function POST(request: NextRequest) {
  const formData = await request.formData();
  const suppliedPasscode = `${formData.get("passcode") ?? ""}`.trim();
  const nextPath = sanitizeNextPath(`${formData.get("next") ?? "/"}`);
  const configuredPasscode = process.env.OTDZEN_OPERATOR_PASSCODE?.trim() ?? "";

  if (!isOperatorAuthEnabled()) {
    return NextResponse.redirect(new URL(nextPath, request.url));
  }

  if (!configuredPasscode || suppliedPasscode !== configuredPasscode) {
    return NextResponse.redirect(buildAccessRedirect(request, nextPath, true));
  }

  const response = NextResponse.redirect(new URL(nextPath, request.url));
  response.cookies.set({
    name: OPERATOR_SESSION_COOKIE,
    value: await getExpectedOperatorSessionToken(),
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: COOKIE_MAX_AGE_SECONDS,
  });
  return response;
}

export async function DELETE() {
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
