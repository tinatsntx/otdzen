"use client";

import { useState } from "react";
import { Sparkles } from "lucide-react";
import type { CompareBoardRow } from "@/lib/types";
import { ConfidencePill, MetricStrip, SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export default function CompareBoard({ rows }: { rows: CompareBoardRow[] }) {
  const [selectedQuoteId, setSelectedQuoteId] = useState<number | null>(rows[0]?.quote_id ?? null);
  const selectedRow = rows.find((row) => row.quote_id === selectedQuoteId) ?? rows[0] ?? null;

  const bestRow = rows[0] ?? null;
  const reviewCount = rows.filter((row) => row.has_suspicious_fees).length;
  const averageConfidence = rows.length
    ? rows.reduce((sum, row) => sum + row.parse_confidence, 0) / rows.length
    : 0;

  if (rows.length === 0) {
    return (
      <Surface tone="default" padding="lg">
        <SectionHeader
          eyebrow="Compare"
          title="No normalized quotes yet."
          description="Upload artifacts or ingest inbound dealer email to populate the compare board."
        />
      </Surface>
    );
  }

  return (
    <div className="space-y-6">
      <MetricStrip
        items={[
          {
            label: "Best clean OTD",
            value: bestRow ? formatMoney(bestRow.clean_otd) : "--",
            detail: bestRow ? bestRow.dealer_name : "No quote available",
            emphasis: "accent",
          },
          {
            label: "Quotes compared",
            value: `${rows.length}`,
            detail: "Comparable rows currently on the board.",
          },
          {
            label: "Need review",
            value: `${reviewCount}`,
            detail: "Quotes carrying suspicious-fee flags.",
          },
          {
            label: "Average confidence",
            value: `${Math.round(averageConfidence * 100)}%`,
            detail: "Normalized parse confidence across the board.",
          },
        ]}
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.15fr)_22rem]">
        <Surface tone="default" padding="lg">
          <SectionHeader
            eyebrow="Flagship view"
            title="Compare offers on the number that matters."
            description="The board emphasizes clean OTD, fee flags, and confidence so the best comparable offer is visually obvious."
          />

          <div className="mt-8 overflow-hidden rounded-[1.5rem] border border-[var(--border-soft)]">
            <div className="space-y-3 p-3 lg:hidden">
              {rows.map((row, index) => {
                const selected = row.quote_id === selectedRow?.quote_id;
                return (
                  <button
                    key={`card-${row.conversation_id}-${row.quote_id}`}
                    type="button"
                    onClick={() => setSelectedQuoteId(row.quote_id)}
                    className={`block w-full rounded-[1.25rem] border px-4 py-4 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)] ${
                      selected
                        ? "border-[rgba(18,181,203,0.35)] bg-[rgba(18,181,203,0.08)]"
                        : "border-[var(--border-soft)] bg-white"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="font-semibold text-[var(--brand-navy)]">{row.dealer_name}</p>
                        <p className="mt-1 truncate text-xs text-[var(--brand-slate)]">{row.request_label}</p>
                      </div>
                      <div className="shrink-0 text-right">
                        <p className="text-lg font-semibold text-[var(--brand-navy)]">{formatMoney(row.clean_otd)}</p>
                        <p className="text-xs text-[var(--brand-slate)]">clean OTD</p>
                      </div>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      {index === 0 ? <StatusChip tone="success">Best clean offer</StatusChip> : null}
                      {row.has_suspicious_fees ? (
                        <StatusChip tone="warning">{formatMoney(row.suspicious_fees_total)} flagged</StatusChip>
                      ) : (
                        <StatusChip tone="success">Clear</StatusChip>
                      )}
                      <ConfidencePill value={row.parse_confidence} />
                      <span className="text-xs text-[var(--brand-slate)]">
                        {formatDelta(row.delta_to_target)} vs target
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
            <div className="hidden overflow-x-auto lg:block">
              <table className="w-full min-w-[64rem] border-collapse text-left">
                <thead className="bg-[var(--surface-muted)] text-[0.72rem] uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                  <tr>
                    <th className="sticky left-0 bg-[var(--surface-muted)] px-4 py-3 font-semibold">Dealer</th>
                    <th className="px-4 py-3 text-right font-semibold">Quoted OTD</th>
                    <th className="px-4 py-3 text-right font-semibold">Clean OTD</th>
                    <th className="px-4 py-3 text-right font-semibold">Fee flags</th>
                    <th className="px-4 py-3 text-right font-semibold">Vs target</th>
                    <th className="px-4 py-3 text-right font-semibold">Vs best</th>
                    <th className="px-4 py-3 text-right font-semibold">Confidence</th>
                    <th className="px-4 py-3 text-right font-semibold">Status</th>
                    <th className="px-4 py-3 text-right font-semibold">Source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-soft)] bg-white text-sm">
                  {rows.map((row, index) => {
                    const selected = row.quote_id === selectedRow?.quote_id;
                    return (
                      <tr
                        key={`${row.conversation_id}-${row.quote_id}`}
                        className={selected ? "bg-[rgba(18,181,203,0.08)]" : index === 0 ? "bg-[rgba(18,181,203,0.04)]" : ""}
                      >
                        <td className="sticky left-0 bg-inherit px-4 py-4">
                          <button
                            type="button"
                            onClick={() => setSelectedQuoteId(row.quote_id)}
                            className="w-full rounded-2xl text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)]"
                          >
                            <div className="flex items-center gap-3">
                              <div>
                                <p className="font-semibold text-[var(--brand-navy)]">{row.dealer_name}</p>
                                <p className="mt-1 text-xs text-[var(--brand-slate)]">{row.request_label}</p>
                              </div>
                              {index === 0 ? <StatusChip tone="success">Best clean offer</StatusChip> : null}
                            </div>
                          </button>
                        </td>
                        <td className="px-4 py-4 text-right text-[var(--brand-slate)]">{formatMoney(row.quoted_otd)}</td>
                        <td className="px-4 py-4 text-right text-lg font-semibold text-[var(--brand-navy)]">
                          {formatMoney(row.clean_otd)}
                        </td>
                        <td className="px-4 py-4 text-right">
                          {row.has_suspicious_fees ? (
                            <StatusChip tone="warning">{formatMoney(row.suspicious_fees_total)}</StatusChip>
                          ) : (
                            <StatusChip tone="success">Clear</StatusChip>
                          )}
                        </td>
                        <td className="px-4 py-4 text-right text-[var(--brand-slate)]">
                          {formatDelta(row.delta_to_target)}
                        </td>
                        <td className="px-4 py-4 text-right text-[var(--brand-slate)]">
                          {formatDelta(row.delta_to_best)}
                        </td>
                        <td className="px-4 py-4 text-right">
                          <div className="flex justify-end">
                            <ConfidencePill value={row.parse_confidence} />
                          </div>
                        </td>
                        <td className="px-4 py-4 text-right">
                          <StatusChip tone={row.has_suspicious_fees ? "warning" : "info"}>
                            {row.quote_status.replace(/_/g, " ")}
                          </StatusChip>
                        </td>
                        <td className="px-4 py-4 text-right">
                          {row.source_artifact_id ? (
                            <a
                              href={artifactContentHref(row.source_artifact_id)}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 text-xs font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-teal)]"
                            >
                              {formatSourceLinkLabel(row.source_content_type)}
                            </a>
                          ) : (
                            <span className="text-xs text-[var(--brand-slate)]">No file</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </Surface>

        <Surface tone="accent" padding="lg" className="self-start xl:sticky xl:top-6" id="compare-quote-detail">
          {selectedRow ? (
            <>
              <SectionHeader
                eyebrow="Quote detail"
                title={selectedRow.dealer_name}
                description={selectedRow.request_label}
              />
              <div className="mt-8 space-y-4">
                <DetailRow label="Quoted OTD" value={formatMoney(selectedRow.quoted_otd)} />
                <DetailRow label="Clean OTD" value={formatMoney(selectedRow.clean_otd)} highlight />
                <DetailRow label="Discount total" value={formatMoney(selectedRow.discount_total)} />
                <DetailRow
                  label="Suspicious fees"
                  value={selectedRow.has_suspicious_fees ? formatMoney(selectedRow.suspicious_fees_total) : "Clear"}
                />
                <DetailRow label="Vs target" value={formatDelta(selectedRow.delta_to_target)} />
                <DetailRow label="Vs best" value={formatDelta(selectedRow.delta_to_best)} />
              </div>

              {selectedRow.source_artifact_id ? (
                <a
                  href={artifactContentHref(selectedRow.source_artifact_id)}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-5 inline-flex w-full justify-center rounded-full border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-teal)]"
                >
                  {formatSourceLinkLabel(selectedRow.source_content_type)}
                </a>
              ) : null}

              <div className="mt-6 flex flex-wrap gap-2">
                <ConfidencePill value={selectedRow.parse_confidence} />
                <StatusChip tone={selectedRow.has_suspicious_fees ? "warning" : "success"}>
                  {selectedRow.has_suspicious_fees ? "Fee flags present" : "Comparable quote"}
                </StatusChip>
              </div>

              <p className="mt-6 text-sm leading-7 text-[var(--brand-slate)]">
                {selectedRow.has_suspicious_fees
                  ? "This quote should not be crowned as best until the flagged fees are clarified or removed."
                  : "This quote is currently structurally clean enough to compare directly against the rest of the board."}
              </p>

              <div className="mt-5 grid gap-2">
                <button
                  type="button"
                  onClick={() => openZenGuideForQuote(selectedRow.quote_id, "Explain this quote in plain English")}
                  className="inline-flex min-h-11 items-center justify-center gap-2 rounded-full border border-[rgba(18,181,203,0.25)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[rgba(18,181,203,0.45)] hover:bg-[var(--surface-ice-soft)]"
                >
                  <Sparkles className="h-4 w-4 text-[var(--brand-teal)]" />
                  Ask ZenGuide
                </button>
                <button
                  type="button"
                  onClick={() => openZenGuideForQuote(selectedRow.quote_id, "Recommend a safe counter using verified data")}
                  className="inline-flex min-h-11 items-center justify-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[rgba(18,181,203,0.35)] hover:bg-[var(--surface-ice-soft)]"
                >
                  <Sparkles className="h-4 w-4 text-[var(--brand-teal)]" />
                  Safe counter
                </button>
              </div>
            </>
          ) : null}
        </Surface>
      </div>
    </div>
  );
}

function DetailRow({
  label,
  value,
  highlight = false,
}: {
  label: string;
  value: string;
  highlight?: boolean;
}) {
  return (
    <div className="rounded-[1.25rem] border border-[var(--border-soft)] bg-white px-4 py-4">
      <p className="text-[0.72rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className={`mt-3 text-xl font-semibold ${highlight ? "text-[var(--brand-navy)]" : "text-[var(--brand-slate)]"}`}>
        {value}
      </p>
    </div>
  );
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}

function artifactContentHref(artifactId: string) {
  return `/api/artifacts/${encodeURIComponent(artifactId)}/content`;
}

function formatSourceLinkLabel(contentType: string | null | undefined) {
  return contentType?.toLowerCase().includes("pdf") ? "Open PDF" : "Open source";
}

function formatDelta(value: number) {
  if (value === 0) {
    return "$0";
  }
  return `${value > 0 ? "+" : "-"}$${Math.abs(value).toLocaleString()}`;
}

function openZenGuideForQuote(quoteId: number, selectedAction: string) {
  window.dispatchEvent(
    new CustomEvent("zenguide:open", {
      detail: {
        context_type: "quote",
        context_id: String(quoteId),
        selected_action: selectedAction,
      },
    }),
  );
}
