export default function AppLoading() {
  return (
    <div className="space-y-6" aria-busy="true" aria-live="polite">
      <div className="h-24 animate-pulse rounded-2xl bg-[var(--surface-muted,var(--surface-polar))]" />
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="h-20 animate-pulse rounded-2xl bg-[var(--surface-muted,var(--surface-polar))]" />
        <div className="h-20 animate-pulse rounded-2xl bg-[var(--surface-muted,var(--surface-polar))]" />
        <div className="h-20 animate-pulse rounded-2xl bg-[var(--surface-muted,var(--surface-polar))]" />
      </div>
      <div className="h-64 animate-pulse rounded-2xl bg-[var(--surface-muted,var(--surface-polar))]" />
      <p className="text-sm text-[var(--brand-slate)]">Loading your workspace…</p>
    </div>
  );
}
