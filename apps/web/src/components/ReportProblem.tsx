"use client";

import { useId, useRef, useState, type FormEvent } from "react";
import { usePathname } from "next/navigation";
import { PrimaryButton, SecondaryButton } from "@otdzen/ui";
import { captureScreenshot, readScreenshot, reportValidationError, type ReportScreenshot } from "@/lib/user-reports";

export default function ReportProblem() {
  const pathname = usePathname();
  const appVersion = process.env.NEXT_PUBLIC_OTDZEN_APP_VERSION ?? "";
  const dialog = useRef<HTMLDialogElement>(null);
  const attempt = useRef<{ body: string; key: string } | null>(null);
  const busy = useRef(false);
  const id = useId();
  const [route, setRoute] = useState("");
  const [note, setNote] = useState("");
  const [screenshot, setScreenshot] = useState<ReportScreenshot | null>(null);
  const [sending, setSending] = useState(false);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [deliveryPending, setDeliveryPending] = useState(false);
  const validationError = reportValidationError(route, appVersion, screenshot, note);
  const locked = sending || reading || deliveryPending;

  function openReport() {
    if (success) {
      setSuccess(false);
      setRoute(pathname ?? "");
    } else if (!route) {
      // Freeze the originating pathname while this draft is open, including retries.
      setRoute(pathname ?? "");
    }
    dialog.current?.showModal();
  }

  async function attach(file: Blob) {
    setReading(true);
    setError(null);
    try {
      setScreenshot(await readScreenshot(file));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not attach this screenshot.");
    } finally {
      setReading(false);
    }
  }

  async function capture() {
    setReading(true);
    setError(null);
    // Hide the dialog so the selected tab captures the page with the problem.
    dialog.current?.close();
    try {
      setScreenshot(await captureScreenshot());
    } catch {
      setError("Screen capture was cancelled or unavailable. Try again or attach a screenshot.");
    } finally {
      setReading(false);
      dialog.current?.showModal();
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current || reading) return;
    if (validationError) {
      setError(validationError);
      return;
    }
    busy.current = true;
    setSending(true);
    setError(null);
    try {
      const body = JSON.stringify({ route, appVersion, note, platform: "web", screenshot });
      if (attempt.current?.body !== body) attempt.current = { body, key: crypto.randomUUID() };
      setDeliveryPending(true);
      const response = await fetch("/api/user-reports", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": attempt.current.key },
        body: attempt.current.body,
      });
      const result = await response.json();
      if (!response.ok) {
        setDeliveryPending(result.detail?.code === "delivery_pending");
        throw new Error(typeof result.detail === "string" ? result.detail : result.detail?.message || "Could not send your report. Your draft has been kept.");
      }
      if (result.status !== "submitted" || !result.reportId) throw new Error("Delivery could not be confirmed. Retry with this draft.");
      setSuccess(true);
      setNote("");
      setScreenshot(null);
      setDeliveryPending(false);
      attempt.current = null;
    } catch (cause) {
      // Preserve the note, screenshot, route and key when submission fails.
      setError(cause instanceof Error ? cause.message : "Could not send your report. Your draft has been kept.");
    } finally {
      busy.current = false;
      setSending(false);
    }
  }

  return (
    <>
      <SecondaryButton size="sm" onClick={openReport} disabled={reading}>Report a problem</SecondaryButton>
      <dialog ref={dialog} aria-labelledby={`${id}-title`} className="fixed inset-0 m-auto max-h-[90vh] w-[calc(100%_-_2rem)] max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl backdrop:bg-slate-950/40">
        <h2 id={`${id}-title`} className="text-xl font-semibold">Report a problem</h2>
        {success ? (
          <div className="mt-4 space-y-4">
            <p role="status">Thanks. Your report was sent.</p>
            <SecondaryButton onClick={() => dialog.current?.close()}>Done</SecondaryButton>
          </div>
        ) : (
          <form onSubmit={submit} className="mt-4 space-y-4">
            <p className="text-sm text-slate-600">Attach a screenshot and optionally describe what happened. Review the screenshot for personal information before sending.</p>
            <div>
              <label htmlFor={`${id}-screenshot`} className="block text-sm font-medium">Screenshot (required)</label>
              <input id={`${id}-screenshot`} name="screenshot" type="file" accept="image/png,image/jpeg" required={!screenshot} disabled={locked} className="mt-2 block w-full text-sm" onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void attach(file);
              }} />
              <p className="my-2 text-xs text-slate-600">PNG or JPEG, up to 4 MiB.</p>
              <SecondaryButton type="button" size="sm" disabled={locked} onClick={() => void capture()}>Capture screen</SecondaryButton>
              {screenshot && (
                // Local preview; Next Image optimization cannot process an in-memory data URL.
                // eslint-disable-next-line @next/next/no-img-element
                <img src={`data:${screenshot.contentType};base64,${screenshot.base64}`} alt="Screenshot attached to your report" className="mt-3 max-h-48 w-full rounded-lg border object-contain" />
              )}
            </div>
            <div>
              <label htmlFor={`${id}-note`} className="block text-sm font-medium">What happened? (optional)</label>
              <textarea id={`${id}-note`} name="note" value={note} onChange={(event) => setNote(event.target.value)} disabled={locked} maxLength={1000} rows={3} className="mt-2 w-full rounded-lg border border-slate-300 p-3 text-sm" />
            </div>
            <div className="space-y-2 text-xs text-slate-600">
              <label className="block">Page (included automatically)<input name="route" value={route} required readOnly className="mt-1 block w-full rounded border bg-slate-50 p-2" /></label>
              <label className="block">App version (included automatically)<input name="appVersion" value={appVersion} required readOnly className="mt-1 block w-full rounded border bg-slate-50 p-2" /></label>
            </div>
            {validationError && <p role="status" className="text-sm text-slate-600">{validationError}</p>}
            {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <PrimaryButton type="submit" disabled={sending || reading || Boolean(validationError)}>{sending ? "Sending…" : deliveryPending ? "Check report status" : error ? "Retry report" : "Send report"}</PrimaryButton>
              <SecondaryButton type="button" onClick={() => dialog.current?.close()}>Close</SecondaryButton>
            </div>
          </form>
        )}
      </dialog>
    </>
  );
}
