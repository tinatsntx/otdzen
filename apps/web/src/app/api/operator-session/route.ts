import { NextRequest, NextResponse } from "next/server";
import {
  OPERATOR_SESSION_COOKIE,
  getExpectedOperatorSessionToken,
  isOperatorAuthEnabled,
  sanitizeNextPath,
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

export async function POST(request: NextRequest) {
  const formData = await request.formData();
  const suppliedPasscode = `${formData.get("passcode") ?? ""}`.trim();
  const nextPath = sanitizeNextPath(`${formData.get("next") ?? "/app"}`);
  const configuredPasscode = process.env.OTDZEN_OPERATOR_PASSCODE?.trim() ?? "";

  if (!isOperatorAuthEnabled()) {
    return buildRedirectResponse(nextPath);
  }

  if (!configuredPasscode || suppliedPasscode !== configuredPasscode) {
    return buildRedirectResponse(buildAccessRedirectPath(nextPath, true));
  }

  const response = buildRedirectResponse(nextPath);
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
