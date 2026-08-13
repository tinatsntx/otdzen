export const BUYER_SESSION_COOKIE = "otdzen_buyer_session";
export const BUYER_ACCESS_PATH = "/auth";
export const DEFAULT_BUYER_APP_PATH = "/app";

const encoder = new TextEncoder();
const decoder = new TextDecoder();
const DEV_DEFAULT_SECRET = "otdzen-local-buyer-secret";

export interface BuyerSession {
  id: number;
  email: string;
  legalName: string;
  homeState: string | null;
  sessionVersion: number;
  iat: number;
  exp: number;
}

function getBuyerSessionSecret(): string {
  const configuredSecret = process.env.OTDZEN_BUYER_SESSION_SECRET?.trim();
  if (configuredSecret) {
    return configuredSecret;
  }

  if (process.env.NODE_ENV === "production") {
    throw new Error("OTDZEN_BUYER_SESSION_SECRET must be set in production");
  }

  return DEV_DEFAULT_SECRET;
}

function bytesToBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function base64UrlToBytes(value: string): Uint8Array {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
  const binary = atob(padded);
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function stringToBase64Url(value: string): string {
  return bytesToBase64Url(encoder.encode(value));
}

function base64UrlToString(value: string): string {
  return decoder.decode(base64UrlToBytes(value));
}

async function signValue(value: string): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(getBuyerSessionSecret()),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign("HMAC", key, encoder.encode(value));
  return bytesToBase64Url(new Uint8Array(signature));
}

export async function createBuyerSessionToken(session: BuyerSession): Promise<string> {
  const payload = stringToBase64Url(JSON.stringify(session));
  const signature = await signValue(payload);
  return `${payload}.${signature}`;
}

async function readSignedBuyerSession(token: string): Promise<BuyerSession | null> {
  const [payload, suppliedSignature] = token.split(".");
  if (!payload || !suppliedSignature) {
    return null;
  }

  const expectedSignature = await signValue(payload);
  if (!expectedSignature || suppliedSignature !== expectedSignature) {
    return null;
  }

  try {
    const parsed = JSON.parse(base64UrlToString(payload)) as Partial<BuyerSession>;
    if (
      typeof parsed.id !== "number" ||
      typeof parsed.email !== "string" ||
      typeof parsed.legalName !== "string" ||
      typeof parsed.sessionVersion !== "number" ||
      parsed.sessionVersion <= 0 ||
      typeof parsed.iat !== "number" ||
      typeof parsed.exp !== "number"
    ) {
      return null;
    }

    const now = Math.floor(Date.now() / 1000);
    if (parsed.exp <= now) {
      return null;
    }

    return {
      id: parsed.id,
      email: parsed.email.trim().toLowerCase(),
      legalName: parsed.legalName,
      homeState: parsed.homeState ?? null,
      sessionVersion: parsed.sessionVersion,
      iat: parsed.iat,
      exp: parsed.exp,
    };
  } catch (error) {
    console.error("Failed to decode buyer session:", error);
    return null;
  }
}

export async function getBuyerSession(token?: string | null): Promise<BuyerSession | null> {
  if (!token) {
    return null;
  }
  if (!token.includes(".")) {
    return null;
  }
  return readSignedBuyerSession(token);
}

export async function isValidBuyerSession(token?: string | null): Promise<boolean> {
  return Boolean(await getBuyerSession(token));
}

export function sanitizeBuyerNextPath(candidate?: string | null): string {
  const normalized = candidate?.trim();
  if (!normalized || !normalized.startsWith("/") || normalized.startsWith("//") || normalized.startsWith("/\\")) {
    return DEFAULT_BUYER_APP_PATH;
  }

  if (/[\r\n]/.test(normalized)) {
    return DEFAULT_BUYER_APP_PATH;
  }

  if (normalized.startsWith(BUYER_ACCESS_PATH)) {
    return DEFAULT_BUYER_APP_PATH;
  }

  return normalized;
}
