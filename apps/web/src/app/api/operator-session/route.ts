import { NextRequest, NextResponse } from "next/server";
import {
  OPERATOR_SESSION_COOKIE,
  authenticateOperatorUser,
  createOperatorSessionToken,
  getExpectedOperatorSessionToken,
  hasConfiguredOperatorUsers,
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
  const nextPath = sanitizeNextPath(`${formData.get("next") ?? "/app"}`);

  if (!isOperatorAuthEnabled()) {
    return buildRedirectResponse(nextPath);
  }

  if (hasConfiguredOperatorUsers()) {
    const email = `${formData.get("email") ?? ""}`.trim();
    const password = `${formData.get("password") ?? ""}`;
    const session = await authenticateOperatorUser(email, password);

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
