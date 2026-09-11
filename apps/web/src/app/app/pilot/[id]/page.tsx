import Link from "next/link";
import { notFound } from "next/navigation";
import { ApiRequestError, fetchApiJsonStrict } from "@/lib/server-api";
export const dynamic = "force-dynamic";

export default async function PilotReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) {
    notFound();
  }
  let report: { lines: string[]; sha256: string };
  try {
    report = await fetchApiJsonStrict(`/api/pilot/engagements/${id}/report`);
  } catch (error) {
    if (error instanceof ApiRequestError && error.status === 404) {
      notFound();
    }
    throw error;
  }
  return <section className="mx-auto max-w-4xl space-y-5 rounded-2xl border bg-white p-5 sm:p-8">
    <Link href="/app" className="text-sm underline">Back to workspace</Link>
    <h1 className="text-3xl font-semibold text-[var(--brand-navy)]">Pilot evidence report</h1>
    <a href={`/api/pilot/engagements/${id}/report.pdf`} className="inline-block rounded-lg bg-[var(--brand-navy)] px-5 py-3 text-white">Download the same report as PDF</a>
    <div className="space-y-3 text-sm leading-6">{report.lines.map((line, index) => <p key={index}>{line}</p>)}</div>
    <p className="break-all text-xs text-[var(--brand-slate)]">Snapshot SHA-256: {report.sha256}</p>
  </section>;
}
