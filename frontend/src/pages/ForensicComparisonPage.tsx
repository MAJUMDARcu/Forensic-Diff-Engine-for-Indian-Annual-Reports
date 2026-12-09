import { useState } from 'react';
import type { AnalysisDetail } from '../types/api';
import { RatioComparisonChart } from '../components/RatioBarChart';

export function ForensicComparisonPage({ analysis }: { analysis: AnalysisDetail | null }) {
  const [selectedIdx, setSelectedIdx] = useState(0);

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
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
          Financial Ratio Comparison & Deterioration Check
        </h2>
        <div className="mt-4">
          <RatioComparisonChart metrics={analysis.metrics} />
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 uppercase text-slate-400">
              <tr>
                <th className="px-3 py-2.5">Ratio / Metric</th>
                <th className="px-3 py-2.5 text-right">Previous</th>
                <th className="px-3 py-2.5 text-right">Current</th>
                <th className="px-3 py-2.5 text-right">YoY %</th>
                <th className="px-3 py-2.5">Signal</th>
                <th className="px-3 py-2.5">Forensic Relevance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {analysis.metrics.map((m) => (
                <tr key={m.id} className="hover:bg-slate-800/30">
                  <td className="px-3 py-2.5 font-medium text-slate-200">{m.metric_name}</td>
                  <td className="px-3 py-2.5 text-right mono-num text-slate-300">
                    {m.previous_value !== null ? m.previous_value.toFixed(2) : 'N/A'}
                  </td>
                  <td className="px-3 py-2.5 text-right mono-num text-slate-100">
                    {m.current_value !== null ? m.current_value.toFixed(2) : 'N/A'}
                  </td>
                  <td className="px-3 py-2.5 text-right mono-num text-slate-300">
                    {m.pct_change !== null ? `${m.pct_change > 0 ? '+' : ''}${m.pct_change.toFixed(1)}%` : '—'}
                  </td>
                  <td className="px-3 py-2.5">
                    {m.is_deterioration ? (
                      <span className="rounded bg-rose-500/20 px-2 py-0.5 text-[11px] font-medium text-rose-300">
                        Deteriorated
                      </span>
                    ) : (
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">
                        Stable / N.A.
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-slate-400">{m.explanation}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
