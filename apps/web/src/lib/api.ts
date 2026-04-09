const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";

export function getApiUrl(path: string): string {
  if (typeof window !== "undefined") {
    return path;
  }

  const baseUrl =
    process.env.OTDZEN_API_URL ??
    process.env.NEXT_PUBLIC_OTDZEN_API_URL ??
    DEFAULT_API_BASE_URL;

  return `${baseUrl}${path}`;
}

export function getPublicApiUrl(path: string): string {
  const publicBaseUrl =
    process.env.NEXT_PUBLIC_OTDZEN_API_URL ??
    process.env.OTDZEN_API_URL ??
    DEFAULT_API_BASE_URL;

  return `${publicBaseUrl}${path}`;
}
