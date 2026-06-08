const IDENTITY_REQUEST_STORAGE_KEY = "otdzen.autopilot.identity.requestId";

export function parseRequestId(value: string | number | null | undefined): number | null {
  const parsed = Number(value ?? "");
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

export function readStoredIdentityRequestId(): number | null {
  if (typeof window === "undefined") {
    return null;
  }
  return (
    parseRequestId(window.sessionStorage.getItem(IDENTITY_REQUEST_STORAGE_KEY)) ??
    parseRequestId(window.localStorage.getItem(IDENTITY_REQUEST_STORAGE_KEY))
  );
}

export function rememberIdentityRequestId(requestId: number | null): void {
  if (typeof window === "undefined" || requestId === null) {
    return;
  }
  const value = String(requestId);
  window.sessionStorage.setItem(IDENTITY_REQUEST_STORAGE_KEY, value);
  window.localStorage.setItem(IDENTITY_REQUEST_STORAGE_KEY, value);
}

export function identityRequestQuery(requestId: number | null): string {
  return requestId === null ? "" : `?request_id=${requestId}`;
}
