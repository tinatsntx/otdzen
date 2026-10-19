import { Loader2 } from "lucide-react";

type ApiErrorPayload = { detail?: string };

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return typeof payload === "object" && payload !== null && "detail" in payload;
}

function PageLoading({ label }: { label: string }) {
  return (
    <main className="min-h-screen bg-[var(--surface-frost)] px-4 py-6 text-[var(--brand-navy)] sm:px-6 lg:px-8">
      <section className="mx-auto max-w-3xl">
        <div className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-6">
          <div className="flex items-center gap-3 text-sm font-semibold text-[var(--brand-slate)]">
            <Loader2 className="h-4 w-4 animate-spin" />
            {label}
          </div>
        </div>
      </section>
    </main>
  );
}

export { isApiErrorPayload, PageLoading };
export type { ApiErrorPayload };
