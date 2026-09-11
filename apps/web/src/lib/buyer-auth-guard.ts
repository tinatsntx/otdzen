import type { NextRequest } from "next/server";

type BuyerAuthIntent = "login" | "register" | "reset" | "reset-confirm";
export type BuyerAuthErrorCode = "invalid" | "recovery" | "rate" | "challenge" | "bot" | "origin";

type BuyerAuthGuardResult =
  | {
      allowed: true;
      clientIp: string;
    }
  | {
      allowed: false;
      error: BuyerAuthErrorCode;
      retryAfterSeconds?: number;
    };

type RateLimitConfig = {
  windowMs: number;
  loginPerIp: number;
  registerPerIp: number;
  loginPerEmail: number;
  registerPerEmail: number;
};

declare global {
  var __otdzenBuyerAuthRateLimitStore: Map<string, number[]> | undefined;
}

const DEFAULT_ALLOWED_ORIGINS = [
  "https://otdzen.app",
  "https://www.otdzen.app",
  "http://localhost:3000",
  "http://127.0.0.1:3000",
];

const rateLimitStore = globalThis.__otdzenBuyerAuthRateLimitStore ?? new Map<string, number[]>();
if (!globalThis.__otdzenBuyerAuthRateLimitStore) {
  globalThis.__otdzenBuyerAuthRateLimitStore = rateLimitStore;
}

function parseEnvInt(name: string, fallback: number): number {
  const raw = process.env[name]?.trim();
  if (!raw) {
    return fallback;
  }

  const parsed = Number.parseInt(raw, 10);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function buyerAuthRateLimitConfig(): RateLimitConfig {
  return {
    windowMs: parseEnvInt("OTDZEN_AUTH_WINDOW_SECONDS", 10 * 60) * 1000,
    loginPerIp: parseEnvInt("OTDZEN_AUTH_LOGIN_PER_IP", 12),
    registerPerIp: parseEnvInt("OTDZEN_AUTH_REGISTER_PER_IP", 6),
    loginPerEmail: parseEnvInt("OTDZEN_AUTH_LOGIN_PER_EMAIL", 8),
    registerPerEmail: parseEnvInt("OTDZEN_AUTH_REGISTER_PER_EMAIL", 3),
  };
}

function normalizeEmail(value: string): string {
  return value.trim().toLowerCase();
}

function getClientIp(request: NextRequest): string {
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) {
    return forwarded.split(",")[0]?.trim() || "unknown";
  }

  return request.headers.get("x-real-ip")?.trim() || "unknown";
}

function allowedOrigins(request: NextRequest): string[] {
  const forwardedHost = request.headers.get("host")?.trim();
  const hostOrigin = forwardedHost ? `https://${forwardedHost}` : null;
  return Array.from(
    new Set([request.nextUrl.origin, ...DEFAULT_ALLOWED_ORIGINS, hostOrigin].filter(Boolean) as string[]),
  );
}

function hasTrustedOrigin(request: NextRequest): boolean {
  const origin = request.headers.get("origin");
  if (!origin) {
    return true;
  }

  return allowedOrigins(request).includes(origin);
}

function hasFilledHoneypot(formData: FormData): boolean {
  return `${formData.get("company_name") ?? ""}`.trim().length > 0;
}

function submittedTooFast(formData: FormData): boolean {
  const startedAtRaw = `${formData.get("started_at") ?? ""}`.trim();
  const startedAt = Number.parseInt(startedAtRaw, 10);
  if (!Number.isFinite(startedAt) || startedAt <= 0) {
    return false;
  }

  const minElapsedMs = parseEnvInt("OTDZEN_AUTH_MIN_ELAPSED_MS", 1500);
  return Date.now() - startedAt < minElapsedMs;
}

function consumeRateLimit(key: string, limit: number, windowMs: number, now: number): { blocked: false } | { blocked: true; retryAfterSeconds: number } {
  const attempts = rateLimitStore.get(key) ?? [];
  const recentAttempts = attempts.filter((timestamp) => now - timestamp < windowMs);
  rateLimitStore.set(key, recentAttempts);

  if (recentAttempts.length >= limit) {
    const retryAfterSeconds = Math.max(Math.ceil((windowMs - (now - recentAttempts[0]!)) / 1000), 1);
    return { blocked: true, retryAfterSeconds };
  }

  recentAttempts.push(now);
  rateLimitStore.set(key, recentAttempts);
  return { blocked: false };
}

function enforceRateLimits(intent: BuyerAuthIntent, clientIp: string, email: string): { allowed: true } | { allowed: false; retryAfterSeconds: number } {
  const config = buyerAuthRateLimitConfig();
  const now = Date.now();
  const ipLimit = intent === "register" ? config.registerPerIp : config.loginPerIp;
  const emailLimit = intent === "register" ? config.registerPerEmail : config.loginPerEmail;
  const ipDecision = consumeRateLimit(`ip:${intent}:${clientIp}`, ipLimit, config.windowMs, now);
  if (ipDecision.blocked) {
    return { allowed: false, retryAfterSeconds: ipDecision.retryAfterSeconds };
  }

  if (email) {
    const emailDecision = consumeRateLimit(`email:${intent}:${email}`, emailLimit, config.windowMs, now);
    if (emailDecision.blocked) {
      return { allowed: false, retryAfterSeconds: emailDecision.retryAfterSeconds };
    }
  }

  return { allowed: true };
}

export function getBuyerTurnstileSiteKey(): string | null {
  const siteKey = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY?.trim();
  const secretKey = process.env.OTDZEN_TURNSTILE_SECRET_KEY?.trim();
  if (!siteKey || !secretKey) {
    return null;
  }
  return siteKey;
}

async function verifyTurnstileToken(formData: FormData, clientIp: string): Promise<boolean> {
  if (!getBuyerTurnstileSiteKey()) {
    return true;
  }

  const secretKey = process.env.OTDZEN_TURNSTILE_SECRET_KEY?.trim();
  if (!secretKey) {
    return true;
  }

  const token = `${formData.get("cf-turnstile-response") ?? ""}`.trim();
  if (!token) {
    return false;
  }

  const payload = new URLSearchParams();
  payload.set("secret", secretKey);
  payload.set("response", token);
  if (clientIp && clientIp !== "unknown") {
    payload.set("remoteip", clientIp);
  }

  try {
    const response = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      headers: {
        "content-type": "application/x-www-form-urlencoded",
      },
      body: payload,
      cache: "no-store",
    });

    if (!response.ok) {
      return false;
    }

    const result = (await response.json()) as { success?: boolean };
    return result.success === true;
  } catch {
    return false;
  }
}

export async function guardBuyerAuthRequest(
  request: NextRequest,
  formData: FormData,
  intent: BuyerAuthIntent,
): Promise<BuyerAuthGuardResult> {
  const clientIp = getClientIp(request);
  if (!hasTrustedOrigin(request)) {
    return { allowed: false, error: "origin" };
  }

  if (hasFilledHoneypot(formData) || submittedTooFast(formData)) {
    return { allowed: false, error: "bot" };
  }

  const email = normalizeEmail(`${formData.get("email") ?? ""}`);
  const rateLimitDecision = enforceRateLimits(intent, clientIp, email);
  if (!rateLimitDecision.allowed) {
    return {
      allowed: false,
      error: "rate",
      retryAfterSeconds: rateLimitDecision.retryAfterSeconds,
    };
  }

  if (intent === "register" && !(await verifyTurnstileToken(formData, clientIp))) {
    return { allowed: false, error: "challenge" };
  }

  return { allowed: true, clientIp };
}
