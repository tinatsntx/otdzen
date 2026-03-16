export const OPERATOR_SESSION_COOKIE = "otdzen_operator_session";
export const OPERATOR_ACCESS_PATH = "/access";
export const DEFAULT_OPERATOR_APP_PATH = "/app";

const encoder = new TextEncoder();
const decoder = new TextDecoder();
const DEFAULT_OPERATOR_NAME = "OTDZEN Operator";
const DEFAULT_OPERATOR_ROLE = "admin";

export interface OperatorSession {
  email: string;
  name: string;
  role: string;
  iat: number;
  exp: number;
}

interface OperatorUserRecord {
  email: string;
  name: string;
  role: string;
  passwordHash: string;
  active: boolean;
}

function getOperatorPasscode(): string {
  return process.env.OTDZEN_OPERATOR_PASSCODE?.trim() ?? "";
}

function getOperatorSessionSecret(): string {
  return process.env.OTDZEN_OPERATOR_SESSION_SECRET?.trim() ?? "";
}

function normalizeEmail(value: string): string {
  return value.trim().toLowerCase();
}

function getOperatorUsers(): OperatorUserRecord[] {
  const raw = process.env.OTDZEN_OPERATOR_USERS_JSON?.trim() ?? "";
  if (!raw) {
    return [];
  }

  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }

    return parsed
      .filter((item): item is Record<string, unknown> => typeof item === "object" && item !== null)
      .map((item) => {
        const email = normalizeEmail(`${item.email ?? ""}`);
        const passwordHash = `${item.password_hash ?? item.passwordHash ?? ""}`.trim();

        if (!email || !passwordHash) {
          return null;
        }

        return {
          email,
          name: `${item.name ?? DEFAULT_OPERATOR_NAME}`.trim() || DEFAULT_OPERATOR_NAME,
          role: `${item.role ?? DEFAULT_OPERATOR_ROLE}`.trim() || DEFAULT_OPERATOR_ROLE,
          passwordHash,
          active: item.active !== false,
        } satisfies OperatorUserRecord;
      })
      .filter((item): item is OperatorUserRecord => Boolean(item));
  } catch (error) {
    console.error("Failed to parse OTDZEN_OPERATOR_USERS_JSON:", error);
    return [];
  }
}

export function hasConfiguredOperatorUsers(): boolean {
  return getOperatorUsers().length > 0;
}

function hasOperatorSessionSecret(): boolean {
  return Boolean(getOperatorSessionSecret());
}

export function usesPasswordOperatorLogin(): boolean {
  return hasConfiguredOperatorUsers() || hasOperatorSessionSecret();
}

export function isOperatorAuthEnabled(): boolean {
  return usesPasswordOperatorLogin() || Boolean(getOperatorPasscode());
}

function getSessionSigningSecret(): string {
  const configuredSecret = getOperatorSessionSecret() || getOperatorPasscode();
  if (configuredSecret) {
    return configuredSecret;
  }

  const firstUser = getOperatorUsers()[0];
  return firstUser?.passwordHash ?? "";
}

function bytesToHex(bytes: Uint8Array): string {
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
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

async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", encoder.encode(value));
  return bytesToHex(new Uint8Array(digest));
}

async function signValue(value: string): Promise<string> {
  const secret = getSessionSigningSecret();
  if (!secret) {
    return "";
  }

  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign("HMAC", key, encoder.encode(value));
  return bytesToBase64Url(new Uint8Array(signature));
}

async function derivePasswordHash(
  password: string,
  salt: string,
  iterations: number,
): Promise<string> {
  const key = await crypto.subtle.importKey("raw", encoder.encode(password), "PBKDF2", false, [
    "deriveBits",
  ]);
  const derived = await crypto.subtle.deriveBits(
    {
      name: "PBKDF2",
      salt: encoder.encode(salt),
      iterations,
      hash: "SHA-256",
    },
    key,
    256,
  );

  return bytesToHex(new Uint8Array(derived));
}

function parseStoredPasswordHash(storedHash: string): {
  algorithm: string;
  iterations: number;
  salt: string;
  digest: string;
} | null {
  const [algorithm, iterationsRaw, salt, digest] = storedHash.split("$");
  const iterations = Number.parseInt(iterationsRaw ?? "", 10);

  if (!algorithm || !salt || !digest || !Number.isFinite(iterations) || iterations <= 0) {
    return null;
  }

  return { algorithm, iterations, salt, digest };
}

export async function verifyOperatorPasswordHash(
  password: string,
  storedHash: string,
): Promise<boolean> {
  const parsed = parseStoredPasswordHash(storedHash);
  if (!parsed || parsed.algorithm !== "pbkdf2_sha256") {
    return false;
  }

  const derivedDigest = await derivePasswordHash(password, parsed.salt, parsed.iterations);
  return derivedDigest === parsed.digest;
}

export async function authenticateOperatorUser(
  email: string,
  password: string,
): Promise<OperatorSession | null> {
  const normalizedEmail = normalizeEmail(email);
  const candidate = getOperatorUsers().find((user) => user.email === normalizedEmail && user.active);

  if (!candidate) {
    return null;
  }

  if (!(await verifyOperatorPasswordHash(password, candidate.passwordHash))) {
    return null;
  }

  const now = Math.floor(Date.now() / 1000);
  return {
    email: candidate.email,
    name: candidate.name,
    role: candidate.role,
    iat: now,
    exp: now + 60 * 60 * 12,
  };
}

export async function createOperatorSessionToken(session: OperatorSession): Promise<string> {
  const payload = stringToBase64Url(JSON.stringify(session));
  const signature = await signValue(payload);

  if (!signature) {
    return "";
  }

  return `${payload}.${signature}`;
}

export async function getExpectedOperatorSessionToken(): Promise<string> {
  const passcode = getOperatorPasscode();

  if (!passcode) {
    return "";
  }

  const sessionSecret = getOperatorSessionSecret() || passcode;
  return sha256Hex(`${sessionSecret}:${passcode}`);
}

async function readSignedOperatorSession(token: string): Promise<OperatorSession | null> {
  const [payload, suppliedSignature] = token.split(".");
  if (!payload || !suppliedSignature) {
    return null;
  }

  const expectedSignature = await signValue(payload);
  if (!expectedSignature || suppliedSignature !== expectedSignature) {
    return null;
  }

  try {
    const parsed = JSON.parse(base64UrlToString(payload)) as Partial<OperatorSession>;
    if (
      typeof parsed.email !== "string" ||
      typeof parsed.name !== "string" ||
      typeof parsed.role !== "string" ||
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
      email: normalizeEmail(parsed.email),
      name: parsed.name,
      role: parsed.role,
      iat: parsed.iat,
      exp: parsed.exp,
    };
  } catch (error) {
    console.error("Failed to decode operator session:", error);
    return null;
  }
}

export async function getOperatorSession(token?: string | null): Promise<OperatorSession | null> {
  if (!isOperatorAuthEnabled()) {
    return null;
  }

  if (!token) {
    return null;
  }

  if (token.includes(".") && usesPasswordOperatorLogin()) {
    return readSignedOperatorSession(token);
  }

  if (token === (await getExpectedOperatorSessionToken())) {
    const now = Math.floor(Date.now() / 1000);
    return {
      email: "legacy-operator@local",
      name: DEFAULT_OPERATOR_NAME,
      role: DEFAULT_OPERATOR_ROLE,
      iat: now,
      exp: now + 60 * 60 * 12,
    };
  }

  return null;
}

export async function isValidOperatorSession(token?: string | null): Promise<boolean> {
  if (!isOperatorAuthEnabled()) {
    return true;
  }

  return Boolean(await getOperatorSession(token));
}

export function sanitizeNextPath(candidate?: string | null): string {
  if (!candidate || !candidate.startsWith("/") || candidate.startsWith("//")) {
    return DEFAULT_OPERATOR_APP_PATH;
  }

  if (candidate.startsWith(OPERATOR_ACCESS_PATH)) {
    return DEFAULT_OPERATOR_APP_PATH;
  }

  return candidate;
}
