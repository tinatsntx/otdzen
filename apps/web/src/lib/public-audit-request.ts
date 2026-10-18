// A client recovery deadline, not a promise about processing time. Covers both
// response headers and the body, including a connection that never settles.
export const PUBLIC_AUDIT_REQUEST_TIMEOUT_MS = 90_000;

export async function requestPublicAuditJson<T>(
  url: string,
  options: RequestInit = {},
  signal?: AbortSignal,
): Promise<{ response: Response; payload: T | null }> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout>;
  let onAbort: () => void;
  const stopped = new Promise<never>((_, reject) => {
    onAbort = () => {
      controller.abort();
      reject(new DOMException("Audit request cancelled", "AbortError"));
    };
    timer = setTimeout(() => {
      controller.abort();
      reject(new Error("The audit response took too long. Your input is still here. Try again or paste the quote text."));
    }, PUBLIC_AUDIT_REQUEST_TIMEOUT_MS);
    signal?.addEventListener("abort", onAbort, { once: true });
    if (signal?.aborted) onAbort();
  });
  try {
    return await Promise.race([
      (async () => {
        const response = await fetch(url, { ...options, signal: controller.signal });
        const payload = await response.json().catch(() => null) as T | null;
        return { response, payload };
      })(),
      stopped,
    ]);
  } finally {
    clearTimeout(timer!);
    signal?.removeEventListener("abort", onAbort!);
  }
}
