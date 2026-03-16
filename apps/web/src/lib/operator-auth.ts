export const OPERATOR_SESSION_COOKIE = "otdzen_operator_session";
export const OPERATOR_ACCESS_PATH = "/access";

const encoder = new TextEncoder();

function getOperatorPasscode(): string {
  return process.env.OTDZEN_OPERATOR_PASSCODE?.trim() ?? "";
}

function getOperatorSessionSecret(): string {
  return process.env.OTDZEN_OPERATOR_SESSION_SECRET?.trim() ?? "";
}

export function isOperatorAuthEnabled(): boolean {
  return Boolean(getOperatorPasscode());
}

async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", encoder.encode(value));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function getExpectedOperatorSessionToken(): Promise<string> {
  const passcode = getOperatorPasscode();

  if (!passcode) {
    return "";
  }

  const sessionSecret = getOperatorSessionSecret() || passcode;
  return sha256Hex(`${sessionSecret}:${passcode}`);
}

export async function isValidOperatorSession(token?: string | null): Promise<boolean> {
  if (!isOperatorAuthEnabled()) {
    return true;
  }

  if (!token) {
    return false;
  }

  return token === (await getExpectedOperatorSessionToken());
}

export function sanitizeNextPath(candidate?: string | null): string {
  if (!candidate || !candidate.startsWith("/") || candidate.startsWith("//")) {
    return "/";
  }

  if (candidate.startsWith(OPERATOR_ACCESS_PATH)) {
    return "/";
  }

  return candidate;
}
