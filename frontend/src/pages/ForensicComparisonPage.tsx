import { Fragment, useState } from 'react';
import { api } from '../services/api';
import type { AnalysisDetail, FinancialLineItem, FinancialMetric } from '../types/api';
import { RatioComparisonChart } from '../components/RatioBarChart';

const STATUS_BADGE_STYLES: Record<string, { label: string; cls: string }> = {
  improved: { label: 'Improved', cls: 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30' },
  deteriorated: { label: 'Deteriorated', cls: 'bg-rose-500/20 text-rose-300 border border-rose-500/30' },
  stable: { label: 'Stable', cls: 'bg-sky-500/15 text-sky-300 border border-sky-500/30' },
  missing_data: { label: 'Missing Data', cls: 'bg-amber-500/20 text-amber-300 border border-amber-500/30' },
  extraction_failed: { label: 'Extraction Failed', cls: 'bg-red-500/20 text-red-300 border border-red-500/30' },
  insufficient_confidence: {
    label: 'Insufficient Confidence',
    cls: 'bg-yellow-500/20 text-yellow-300 border border-yellow-500/30',
  },
  not_applicable: { label: 'Not Applicable', cls: 'bg-violet-500/20 text-violet-300 border border-violet-500/30' },
};

function formatMetricValue(val: number | null, unit: string): string {
  if (val === null || Number.isNaN(val)) return 'N/A';
  if (unit === '%' || unit === 'percent') return `${val.toFixed(2)}%`;
  if (unit === 'x' || unit === 'ratio') return `${val.toFixed(2)}x`;
  if (unit.startsWith('INR') || unit === 'amount') return `INR ${val.toLocaleString('en-IN', { maximumFractionDigits: 2 })} Cr`;
  return `${val.toFixed(2)} ${unit}`;
}

function MetricStatusBadge({ status, isDeterioration }: { status?: string; isDeterioration: boolean }) {
  const key = status || (isDeterioration ? 'deteriorated' : 'stable');
  const style = STATUS_BADGE_STYLES[key] ?? {
    label: key.replace(/_/g, ' '),
    cls: 'bg-slate-800 text-slate-300 border border-slate-700',
  };
  return <span className={`inline-block rounded px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${style.cls}`}>{style.label}</span>;
}

const CANONICAL_FIELD_OPTIONS = [
  'revenue',
  'other_income',
  'ebit',
  'profit_before_tax',
  'profit_after_tax',
  'interest_expense',
  'interest_income',
  'depreciation',
  'total_assets',
  'total_liabilities',
  'current_assets',
  'current_liabilities',
  'cash_and_equivalents',
  'trade_receivables',
  'inventories',
  'equity',
  'total_debt',
  'long_term_borrowings',
  'short_term_borrowings',
  'debt_securities',
  'subordinated_liabilities',
  'loans_advances',
  'operating_cash_flow',
  'investing_cash_flow',
  'financing_cash_flow',
  'capital_expenditure',
];

const UNIT_OPTIONS = ['crores', 'lakhs', 'millions', 'thousands', 'rupees'];

const SCOPE_OPTIONS = ['consolidated', 'standalone'];

export function ForensicComparisonPage({
  analysis,
  onAnalysisUpdated,
}: {
  analysis: AnalysisDetail | null;
  onAnalysisUpdated?: (updated: AnalysisDetail) => void;
}) {
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [expandedMetricId, setExpandedMetricId] = useState<number | null>(null);
  const [showAllLineItems, setShowAllLineItems] = useState(false);
  const [inspectedItem, setInspectedItem] = useState<FinancialLineItem | null>(null);
  const [lineItemsOverride, setLineItemsOverride] = useState<Record<number, FinancialLineItem>>({});
  const [adjValue, setAdjValue] = useState('');
  const [adjNote, setAdjNote] = useState('');
  const [adjUnit, setAdjUnit] = useState('crores');
  const [adjCanonicalField, setAdjCanonicalField] = useState('');
  const [adjScope, setAdjScope] = useState('consolidated');
  const [saveToRegistry, setSaveToRegistry] = useState(false);
  const [adjMsg, setAdjMsg] = useState<string | null>(null);
  const [savingAdj, setSavingAdj] = useState(false);
  const [recalculating, setRecalculating] = useState(false);
  const [recalcMsg, setRecalcMsg] = useState<string | null>(null);

  if (!analysis) {
    return (
      <div className="terminal-card p-8 text-center text-sm text-slate-400">
        Select an analysis run to inspect side-by-side section diffs and financial ratio movements.
      </div>
    );
  }

  const diffs = analysis.section_diffs_json ?? [];
  const activeDiff = diffs[selectedIdx] ?? diffs[0];

  return (
    <div className="space-y-6">
      {/* Side-by-side Textual Section Diff */}
      <div className="terminal-card p-5">
        <div className="flex flex-col justify-between gap-3 border-b border-slate-800 pb-3 sm:flex-row sm:items-center">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
              Section-by-Section Disclosure Diff
            </h2>
            <p className="text-xs text-slate-400">
              {analysis.previous_fiscal_year} vs {analysis.current_fiscal_year}
            </p>
          </div>
          {diffs.length > 0 && (
            <select
              value={selectedIdx}
              onChange={(e) => setSelectedIdx(Number(e.target.value))}
              className="rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
            >
              {diffs.map((d, idx) => (
                <option key={d.section_type} value={idx}>
                  {d.title} (Sim: {(d.similarity_ratio * 100).toFixed(0)}%)
                </option>
              ))}
            </select>
          )}
        </div>

        {activeDiff ? (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
              <span>Prior Pages: <strong className="text-slate-200">{activeDiff.previous_pages}</strong></span>
              <span>Current Pages: <strong className="text-slate-200">{activeDiff.current_pages}</strong></span>
              <span>
                Text Similarity: <strong className="mono-num text-sky-300">{(activeDiff.similarity_ratio * 100).toFixed(1)}%</strong>
              </span>
              {!activeDiff.extraction_reliable && (
                <span className="rounded bg-amber-500/20 px-2 py-0.5 text-amber-300">
                  Extraction Unreliable / Unmatched
                </span>
              )}
            </div>

            {activeDiff.note && (
              <div className="rounded border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-amber-200">
                {activeDiff.note}
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="rounded border border-rose-500/20 bg-rose-950/15 p-3">
                <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-rose-300">
                  Removed / Unmatched Prior Disclosures ({activeDiff.removed_sentences.length})
                </div>
                <div className="max-h-64 space-y-2 overflow-y-auto text-xs text-slate-300">
                  {activeDiff.removed_sentences.length === 0 && (
                    <div className="text-slate-500">No material sentences removed.</div>
                  )}
                  {activeDiff.removed_sentences.map((s, i) => (
                    <div key={i} className="rounded border border-rose-500/20 bg-slate-950/60 p-2">
                      <span className="mr-1.5 font-mono text-[10px] text-rose-400">[p.{s.page}]</span>
                      {s.text}
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded border border-emerald-500/20 bg-emerald-950/15 p-3">
                <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
                  Newly Introduced Current Disclosures ({activeDiff.added_sentences.length})
                </div>
                <div className="max-h-64 space-y-2 overflow-y-auto text-xs text-slate-300">
                  {activeDiff.added_sentences.length === 0 && (
                    <div className="text-slate-500">No novel sentences added.</div>
                  )}
                  {activeDiff.added_sentences.map((s, i) => (
                    <div key={i} className="rounded border border-emerald-500/20 bg-slate-950/60 p-2">
                      <span className="mr-1.5 font-mono text-[10px] text-emerald-400">[p.{s.page}]</span>
                      {s.text}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        ) : (
          <div className="py-6 text-center text-xs text-slate-400">No matched sections available.</div>
        )}
      </div>

      {/* Financial Ratio Comparison */}
      <div className="terminal-card p-5">
        <div className="flex flex-col justify-between gap-2 border-b border-slate-800 pb-3 sm:flex-row sm:items-center">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
              Financial Ratio Comparison & Provenance Audit
            </h2>
            <p className="text-xs text-slate-400">
              Sector Profile: <span className="text-sky-300">{analysis.sector_profile_used}</span> · Financial Coverage:{' '}
              <span className="mono-num text-emerald-300">
                {((analysis.financial_data_coverage ?? 0) * 100).toFixed(0)}%
              </span>{' '}
              · Extraction Confidence:{' '}
              <span className="mono-num text-sky-300">
                {((analysis.financial_extraction_confidence ?? 0) * 100).toFixed(0)}%
              </span>
            </p>
          </div>
          {(analysis.insufficient_evidence_categories?.length ?? 0) > 0 && (
            <span className="rounded border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-[11px] font-medium text-amber-200">
              Low-evidence safeguard active ({analysis.insufficient_evidence_categories.join(', ')})
            </span>
          )}
        </div>

        <div className="mt-4">
          <RatioComparisonChart metrics={analysis.metrics} />
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 uppercase text-slate-400">
              <tr>
                <th className="px-3 py-2.5">Ratio / Metric (Unit)</th>
                <th className="px-3 py-2.5 text-right">Previous</th>
                <th className="px-3 py-2.5 text-right">Current</th>
                <th className="px-3 py-2.5 text-right">YoY %</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Confidence</th>
                <th className="px-3 py-2.5">Forensic Relevance & Provenance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {analysis.metrics.map((m: FinancialMetric) => {
                const isExpanded = expandedMetricId === m.id;
                const prov = (m.provenance_json ?? {}) as {
                  previous_inputs?: Record<string, unknown>[];
                  current_inputs?: Record<string, unknown>[];
                  formula?: string;
                };
                return (
                  <Fragment key={m.id}>
                    <tr className="hover:bg-slate-800/30">
                      <td className="px-3 py-2.5 font-medium text-slate-200">
                        <div>{m.metric_name}</div>
                        <div className="text-[10px] font-normal text-slate-500">Unit: {m.unit}</div>
                      </td>
                      <td className="px-3 py-2.5 text-right mono-num text-slate-300 whitespace-nowrap">
                        {formatMetricValue(m.previous_value, m.unit)}
                      </td>
                      <td className="px-3 py-2.5 text-right mono-num text-slate-100 whitespace-nowrap">
                        {formatMetricValue(m.current_value, m.unit)}
                      </td>
                      <td className="px-3 py-2.5 text-right mono-num text-slate-300 whitespace-nowrap">
                        {m.pct_change !== null
                          ? `${m.pct_change > 0 ? '+' : ''}${m.pct_change.toFixed(1)}%`
                          : m.previous_value !== null && m.current_value !== null && Math.abs(m.previous_value) < 0.05
                          ? 'Suppressed (near-zero base)'
                          : '—'}
                      </td>
                      <td className="px-3 py-2.5">
                        <MetricStatusBadge status={m.status} isDeterioration={m.is_deterioration} />
                      </td>
                      <td className="px-3 py-2.5 text-[11px] mono-num text-slate-400 whitespace-nowrap">
                        P: {((m.previous_confidence ?? 0) * 100).toFixed(0)}% · C:{' '}
                        {((m.current_confidence ?? 0) * 100).toFixed(0)}%
                      </td>
                      <td className="px-3 py-2.5 text-slate-300">
                        <div>{m.explanation}</div>
                        {m.status_reason && (
                          <div className="mt-1 text-[11px] text-slate-400">{m.status_reason}</div>
                        )}
                        <button
                          type="button"
                          onClick={() => setExpandedMetricId(isExpanded ? null : m.id)}
                          className="mt-1.5 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] font-medium text-sky-300 hover:border-sky-500/50"
                        >
                          {isExpanded ? 'Hide Source Inputs' : 'Inspect Source Inputs'}
                        </button>
                      </td>
                    </tr>
                    {isExpanded && (
                      <tr className="bg-slate-950/70">
                        <td colSpan={7} className="px-4 py-3 text-[11px] text-slate-300">
                          <div className="mb-2">
                            <span className="font-semibold text-sky-300">Verified Formula:</span>{' '}
                            <span className="font-mono text-slate-200">{m.formula_description || prov.formula || 'Standard ratio'}</span>
                          </div>
                          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                            {(
                              [
                                { key: 'previous_inputs', label: `${analysis.previous_fiscal_year} Source Inputs` },
                                { key: 'current_inputs', label: `${analysis.current_fiscal_year} Source Inputs` },
                              ] as const
                            ).map(({ key, label }) => {
                              const inputs = prov[key] ?? [];
                              return (
                                <div key={key} className="rounded border border-slate-800 bg-slate-900/60 p-2.5">
                                  <div className="mb-1.5 font-semibold uppercase tracking-wider text-slate-400">
                                    {label}
                                  </div>
                                  {inputs.length === 0 ? (
                                    <div className="text-slate-500">No source line items extracted for this period.</div>
                                  ) : (
                                    <div className="space-y-1.5">
                                      {inputs.map((info, idx) => (
                                        <div key={`${String(info.field ?? idx)}-${idx}`} className="rounded border border-slate-800/70 bg-slate-950/60 px-2 py-1">
                                          <div className="flex justify-between gap-2">
                                            <span className="font-mono text-sky-300">{String(info.field ?? 'item')}</span>
                                            <span className="mono-num text-slate-200">
                                              INR {Number(info.normalized_crores ?? 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })} Cr
                                            </span>
                                          </div>
                                          <div className="text-[10px] text-slate-400">
                                            {String(info.label ?? '')}
                                            {info.original_amount !== undefined ? ` (raw: ${String(info.original_amount)} ${String(info.original_unit ?? '')})` : ''}
                                            {info.page ? ` · p.${String(info.page)}` : ''}
                                            {info.column_header ? ` · ${String(info.column_header)}` : ''}
                                            {info.basis ? ` · ${String(info.basis)}` : ''}
                                            {info.method ? ` · ${String(info.method)}` : ''}
                                            {info.confidence !== undefined
                                              ? ` · conf ${(Number(info.confidence) * 100).toFixed(0)}%`
                                              : ''}
                                          </div>
                                        </div>
                                      ))}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Raw Financial Line Item Provenance Table */}
      {(analysis.line_items?.length ?? 0) > 0 && (
        <div className="terminal-card p-5">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div>
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
                Extracted Financial Statement Line Items ({analysis.line_items?.length ?? 0})
              </h2>
              <p className="text-xs text-slate-400">
                Direct statement provenance with original units, page references, column headers, and extraction confidence.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={recalculating}
                onClick={async () => {
                  setRecalculating(true);
                  setRecalcMsg(null);
                  try {
                    const refreshed = await api.recalculateAnalysis(analysis.id);
                    onAnalysisUpdated?.(refreshed);
                    setRecalcMsg(
                      `Recalculated ratios using analyst adjustments (Coverage ${(refreshed.financial_data_coverage * 100).toFixed(0)}%).`
                    );
                  } catch (err) {
                    setRecalcMsg(err instanceof Error ? err.message : 'Recalculation failed.');
                  } finally {
                    setRecalculating(false);
                  }
                }}
                className="rounded border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-50"
              >
                {recalculating ? 'Recalculating...' : 'Recalculate Affected Ratios'}
              </button>
              <button
                type="button"
                onClick={() => setShowAllLineItems((prev) => !prev)}
                className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-sky-300 hover:border-sky-500/50"
              >
                {showAllLineItems ? 'Hide Line Items' : 'Show Extracted Line Items'}
              </button>
            </div>
          </div>
          {recalcMsg && (
            <div className="mt-3 rounded border border-emerald-500/30 bg-emerald-950/20 px-3 py-2 text-xs text-emerald-200">
              {recalcMsg}
            </div>
          )}
          {showAllLineItems && (
            <div className="mt-4 max-h-96 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-slate-950 uppercase text-slate-400">
                  <tr>
                    <th className="px-2.5 py-2">FY</th>
                    <th className="px-2.5 py-2">Statement (Basis)</th>
                    <th className="px-2.5 py-2">Canonical Field</th>
                    <th className="px-2.5 py-2">Original Label</th>
                    <th className="px-2.5 py-2 text-right">Original Amount</th>
                    <th className="px-2.5 py-2 text-right">Normalized (INR Cr)</th>
                    <th className="px-2.5 py-2">Page / Col</th>
                    <th className="px-2.5 py-2">Method / Conf</th>
                    <th className="px-2.5 py-2">Evidence & Audit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {(analysis.line_items ?? []).map((rawLi) => {
                    const li = lineItemsOverride[rawLi.id] ?? rawLi;
                    return (
                      <tr key={li.id} className="hover:bg-slate-800/30">
                        <td className="px-2.5 py-2 whitespace-nowrap text-slate-300">{li.fiscal_year}</td>
                        <td className="px-2.5 py-2 whitespace-nowrap text-slate-400">
                          {li.statement_type} ({li.reporting_basis})
                        </td>
                        <td className="px-2.5 py-2 font-mono text-sky-300">{li.canonical_field}</td>
                        <td className="px-2.5 py-2 text-slate-200">{li.original_label}</td>
                        <td className="px-2.5 py-2 text-right mono-num whitespace-nowrap text-slate-300">
                          {li.original_amount.toLocaleString('en-IN', { maximumFractionDigits: 2 })} ({li.original_unit})
                        </td>
                        <td className="px-2.5 py-2 text-right mono-num whitespace-nowrap font-semibold text-slate-100">
                          <div>{li.normalized_amount_crores.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</div>
                          {li.analyst_adjusted_amount_crores !== null && li.analyst_adjusted_amount_crores !== undefined && (
                            <div className="text-[10px] text-amber-300">
                              Adj: {li.analyst_adjusted_amount_crores.toLocaleString('en-IN', { maximumFractionDigits: 2 })}
                            </div>
                          )}
                        </td>
                        <td className="px-2.5 py-2 whitespace-nowrap text-slate-400">
                          p.{li.pdf_page_number} · {li.column_header || '-'}
                        </td>
                        <td className="px-2.5 py-2 whitespace-nowrap text-slate-400">
                          {li.extraction_method} ({(li.extraction_confidence * 100).toFixed(0)}%)
                        </td>
                        <td className="px-2.5 py-2 whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => {
                              setInspectedItem(li);
                              setAdjValue(String(li.analyst_adjusted_amount_crores ?? li.normalized_amount_crores));
                              setAdjNote('');
                              setAdjUnit(li.original_unit || 'crores');
                              setAdjCanonicalField(li.canonical_field || '');
                              setAdjScope(li.reporting_basis || 'consolidated');
                              setSaveToRegistry(false);
                              setAdjMsg(null);
                            }}
                            className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] font-medium text-sky-300 hover:border-sky-500/60"
                          >
                            Inspect Page & Audit
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {inspectedItem && (() => {
            const activeItem = lineItemsOverride[inspectedItem.id] ?? inspectedItem;
            const repId =
              activeItem.fiscal_year === analysis.previous_fiscal_year
                ? analysis.previous_report_id
                : analysis.current_report_id;
            const bbox = activeItem.bbox_json;
            const bboxQuery =
              bbox && bbox.length === 4
                ? `?x0=${bbox[0]}&y0=${bbox[1]}&x1=${bbox[2]}&y1=${bbox[3]}`
                : '';
            const imgUrl = `/api/v1/reports/${repId}/pages/${activeItem.pdf_page_number}/image${bboxQuery}`;
            return (
              <div className="mt-5 rounded border border-sky-500/40 bg-slate-950/85 p-4 text-xs">
                <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                  <div>
                    <span className="font-mono text-sky-300">{activeItem.canonical_field}</span> ·{' '}
                    <span className="font-semibold text-white">{activeItem.original_label}</span> ({activeItem.fiscal_year}, p.{activeItem.pdf_page_number})
                  </div>
                  <button
                    type="button"
                    onClick={() => setInspectedItem(null)}
                    className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-800"
                  >
                    Close
                  </button>
                </div>

                <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
                  <div className="space-y-2">
                    <div className="font-semibold uppercase tracking-wider text-slate-400">
                      Original PDF Page {activeItem.pdf_page_number} (Highlighted Source Region)
                    </div>
                    <div className="max-h-[420px] overflow-auto rounded border border-slate-800 bg-slate-900 p-2">
                      <img
                        src={imgUrl}
                        alt={`Report page ${activeItem.pdf_page_number}`}
                        className="w-full rounded"
                      />
                    </div>
                  </div>

                  <div className="space-y-3">
                    <div className="rounded border border-slate-800 bg-slate-900/60 p-3 space-y-1">
                      <div>
                        <span className="text-slate-400">Verbatim Extracted Text:</span>{' '}
                        <span className="font-mono text-slate-100">{activeItem.raw_ocr_text || String(activeItem.original_amount)}</span>
                      </div>
                      <div>
                        <span className="text-slate-400">Original Normalized (Immutable):</span>{' '}
                        <span className="mono-num font-semibold text-white">INR {activeItem.normalized_amount_crores.toLocaleString('en-IN')} Cr</span>{' '}
                        <span className="text-slate-400">({activeItem.extraction_method}, conf {(activeItem.extraction_confidence * 100).toFixed(0)}%)</span>
                      </div>
                    </div>

                    {(activeItem.validation_checks_json?.length ?? 0) > 0 && (
                      <div className="rounded border border-slate-800 bg-slate-900/60 p-3">
                        <div className="mb-1.5 font-semibold uppercase tracking-wider text-slate-400">
                          Accounting Consistency Checks
                        </div>
                        <div className="space-y-1">
                          {(activeItem.validation_checks_json ?? []).map((chk, idx) => (
                            <div key={idx} className="flex items-start gap-2">
                              <span
                                className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                  chk.passed ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'
                                }`}
                              >
                                {chk.passed ? 'PASS' : 'FAIL'}
                              </span>
                              <span className="text-slate-300">{chk.detail || chk.check}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {(activeItem.alternative_candidates_json?.length ?? 0) > 0 && (
                      <div className="rounded border border-slate-800 bg-slate-900/60 p-3">
                        <div className="mb-1.5 font-semibold uppercase tracking-wider text-slate-400">
                          Alternative OCR Candidates (Cell-Level Multi-Variant)
                        </div>
                        <div className="space-y-1">
                          {(activeItem.alternative_candidates_json ?? []).map((cand, idx) => (
                            <div key={idx} className="flex justify-between rounded bg-slate-950/70 px-2 py-1 text-[11px]">
                              <span className="font-mono text-slate-300">
                                {cand.method}: "{cand.raw_text}" {cand.edge_clip_warning ? '(clip risk)' : ''}
                              </span>
                              <span className="mono-num text-sky-300">
                                {cand.normalized_crores?.toLocaleString('en-IN')} Cr ({((cand.confidence ?? 0) * 100).toFixed(0)}%)
                                {cand.supported_by_identity ? ' ✓ identity' : ''}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="rounded border border-amber-500/30 bg-amber-950/15 p-3">
                      <div className="mb-2 font-semibold uppercase tracking-wider text-amber-300">
                        Manual Analyst Correction &amp; Knowledge Promotion (Preserves Original)
                      </div>
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <div>
                          <label className="mb-1 block text-[10px] uppercase text-slate-400">Adjusted Value (INR Cr)</label>
                          <input
                            type="number"
                            step="0.01"
                            value={adjValue}
                            onChange={(e) => setAdjValue(e.target.value)}
                            placeholder="Adjusted value (INR Cr)"
                            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                          />
                        </div>
                        <div>
                          <label className="mb-1 block text-[10px] uppercase text-slate-400">Reporting Unit</label>
                          <select
                            value={adjUnit}
                            onChange={(e) => setAdjUnit(e.target.value)}
                            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                          >
                            {UNIT_OPTIONS.map((u) => (
                              <option key={u} value={u}>
                                {u}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="mb-1 block text-[10px] uppercase text-slate-400">Canonical Concept</label>
                          <select
                            value={adjCanonicalField}
                            onChange={(e) => setAdjCanonicalField(e.target.value)}
                            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                          >
                            {!CANONICAL_FIELD_OPTIONS.includes(adjCanonicalField) && adjCanonicalField && (
                              <option value={adjCanonicalField}>{adjCanonicalField}</option>
                            )}
                            {CANONICAL_FIELD_OPTIONS.map((cf) => (
                              <option key={cf} value={cf}>
                                {cf}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="mb-1 block text-[10px] uppercase text-slate-400">Reporting Scope</label>
                          <select
                            value={adjScope}
                            onChange={(e) => setAdjScope(e.target.value)}
                            className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                          >
                            {SCOPE_OPTIONS.map((sc) => (
                              <option key={sc} value={sc}>
                                {sc}
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>
                      <input
                        type="text"
                        value={adjNote}
                        onChange={(e) => setAdjNote(e.target.value)}
                        placeholder="Audit reason (e.g., visual scan check p.46 / unit in lakhs)"
                        className="mt-2 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                      />
                      <label className="mt-2 flex items-center gap-2 text-[11px] text-slate-300">
                        <input
                          type="checkbox"
                          checked={saveToRegistry}
                          onChange={(e) => setSaveToRegistry(e.target.checked)}
                          className="rounded border-slate-600 bg-slate-950"
                        />
                        <span>Save verified label/concept mapping to Persistent Knowledge Registry</span>
                      </label>
                      <div className="mt-2.5 flex flex-wrap items-center gap-3">
                        <button
                          type="button"
                          disabled={savingAdj || !adjNote.trim() || !adjValue}
                          onClick={async () => {
                            const num = Number(adjValue);
                            if (Number.isNaN(num)) return;
                            setSavingAdj(true);
                            setAdjMsg(null);
                            try {
                              const updated = await api.correctLineItem(activeItem.id, {
                                adjusted_amount_crores: num,
                                analyst_note: adjNote.trim(),
                                corrected_unit: adjUnit,
                                corrected_canonical_field: adjCanonicalField || undefined,
                                corrected_reporting_scope: adjScope,
                                save_to_knowledge_registry: saveToRegistry,
                              });
                              setLineItemsOverride((prev) => ({ ...prev, [updated.id]: updated }));
                              setInspectedItem(updated);
                              setAdjNote('');
                              setAdjMsg(
                                saveToRegistry
                                  ? 'Audited adjustment saved & promoted to Knowledge Registry. Click "Recalculate Affected Ratios" above to apply.'
                                  : 'Auditable adjustment saved; click "Recalculate Affected Ratios" above to recompute ratios.'
                              );
                            } catch (err) {
                              setAdjMsg(err instanceof Error ? err.message : 'Save failed');
                            } finally {
                              setSavingAdj(false);
                            }
                          }}
                          className="rounded bg-amber-600 px-3 py-1 text-[11px] font-medium text-white hover:bg-amber-500 disabled:opacity-50"
                        >
                          {savingAdj ? 'Saving...' : 'Record Audited Adjustment'}
                        </button>
                        {adjMsg && <span className="text-[11px] text-amber-200">{adjMsg}</span>}
                      </div>

                      {(activeItem.correction_history_json?.length ?? 0) > 0 && (
                        <div className="mt-2.5 space-y-1 border-t border-amber-500/20 pt-2">
                          <div className="text-[10px] font-semibold uppercase text-slate-400">Audit Trail</div>
                          {(activeItem.correction_history_json ?? []).map((h, i) => (
                            <div key={i} className="text-[10px] text-slate-300">
                              <span className="font-mono text-slate-400">{h.timestamp.slice(0, 19)}</span> · Original{' '}
                              {h.original_normalized_crores} Cr → Adjusted <strong>{h.new_adjusted_amount_crores} Cr</strong> ({h.analyst_note})
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            );
          })()}
        </div>
      )}
    </div>
  );
}
