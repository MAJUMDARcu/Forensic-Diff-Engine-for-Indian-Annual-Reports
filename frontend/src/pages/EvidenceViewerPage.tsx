import { useMemo, useState } from 'react';
import type { AnalysisDetail } from '../types/api';
import { SeverityPill } from '../components/ScoreBadge';

const HIGHLIGHT_TERMS = [
  'qualified opinion',
  'adverse opinion',
  'disclaimer',
  'going concern',
  'material uncertainty',
  'liquidity stress',
  'asset-liability mismatch',
  'default',
  'delayed payments',
  'debt restructuring',
  'forensic audit',
  'regulatory inspection',
  'unsecured',
  'interest-free',
  'overdue',
  'invocation of guarantee',
  'not operating effectively',
  'extended the useful life',
];

function HighlightedEvidence({ text }: { text: string }) {
  const { splitRegex, matchRegex } = useMemo(() => {
    const joined = HIGHLIGHT_TERMS.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
    return {
      splitRegex: new RegExp(`(${joined})`, 'gi'),
      matchRegex: new RegExp(`^(?:${joined})$`, 'i'),
    };
  }, []);
  const parts = text.split(splitRegex);
  return (
    <span>
      {parts.map((part, idx) =>
        matchRegex.test(part) ? (
          <mark key={idx} className="rounded bg-amber-500/25 px-1 text-amber-200">
            {part}
          </mark>
        ) : (
          <span key={idx}>{part}</span>
        )
      )}
    </span>
  );
}

export function EvidenceViewerPage({ analysis }: { analysis: AnalysisDetail | null }) {
  const [categoryFilter, setCategoryFilter] = useState<string>('all');

  if (!analysis) {
    return (
      <div className="terminal-card p-8 text-center text-sm text-slate-400">
        Select an analysis run to inspect page-referenced evidence and alternative explanations.
      </div>
    );
  }

  const categories = ['all', ...Array.from(new Set(analysis.flags.map((f) => f.category)))];
  const filtered =
    categoryFilter === 'all'
      ? analysis.flags
      : analysis.flags.filter((f) => f.category === categoryFilter);

  return (
    <div className="space-y-4">
      <div className="terminal-card flex flex-wrap items-center justify-between gap-3 p-4">
        <div>
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Page-Referenced Forensic Evidence ({filtered.length} signals)
          </h2>
          <p className="text-xs text-slate-400">
            Every flag preserves source page reference, prior vs. current observations, score rationale, and benign alternatives.
          </p>
        </div>
        <select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
        >
          {categories.map((c) => (
            <option key={c} value={c}>
              {c === 'all' ? 'All Categories' : c.replace(/_/g, ' ')}
            </option>
          ))}
        </select>
      </div>

      {filtered.length === 0 && (
        <div className="terminal-card p-8 text-center text-xs text-slate-400">
          No warning flags matched this filter.
        </div>
      )}

      <div className="space-y-4">
        {filtered.map((flag) => (
          <div key={flag.id} className="terminal-card p-5">
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityPill severity={flag.severity} />
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] uppercase text-slate-300">
                    {flag.category.replace(/_/g, ' ')}
                  </span>
                  <span className="text-xs text-slate-400">Section: {flag.section_name}</span>
                </div>
                <h3 className="mt-2 text-base font-semibold text-white">{flag.title}</h3>
              </div>

              <div className="flex flex-col items-end text-xs">
                <span className="font-semibold mono-num text-sky-300">
                  +{flag.score_contribution.toFixed(1)} module pts
                </span>
                <span className="mt-0.5 text-slate-400">
                  Confidence: <strong className="uppercase text-slate-200">{flag.confidence_level}</strong>
                </span>
                <span className="mt-0.5 font-mono text-slate-400">
                  Curr p.{flag.page_number ?? 'N/A'} | Prev p.{flag.previous_page_number ?? 'N/A'}
                </span>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 text-xs">
              <div className="rounded border border-slate-800 bg-slate-950/60 p-3">
                <div className="font-semibold uppercase tracking-wider text-slate-400">
                  Previous Year Observation
                </div>
                <p className="mt-1 text-slate-300">{flag.previous_observation}</p>
              </div>
              <div className="rounded border border-slate-800 bg-slate-950/60 p-3">
                <div className="font-semibold uppercase tracking-wider text-slate-400">
                  Current Year Observation
                </div>
                <p className="mt-1 text-slate-200">{flag.current_observation}</p>
              </div>
            </div>

            <div className="mt-3 rounded border border-amber-500/20 bg-slate-950 p-3 text-xs">
              <div className="font-semibold uppercase tracking-wider text-amber-300">
                Extracted Supporting Evidence (p.{flag.page_number ?? 'N/A'})
              </div>
              <p className="mt-1 leading-relaxed text-slate-200">
                <HighlightedEvidence text={flag.evidence_snippet} />
              </p>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 text-xs">
              <div>
                <span className="font-semibold text-slate-300">Why It Matters: </span>
                <span className="text-slate-400">{flag.change_explanation}</span>
                {flag.financial_relevance && (
                  <div className="mt-1">
                    <span className="font-semibold text-sky-300">Financial Relevance: </span>
                    <span className="text-slate-300">{flag.financial_relevance}</span>
                  </div>
                )}
                <div className="mt-1">
                  <span className="font-semibold text-slate-300">Score Rationale: </span>
                  <span className="text-slate-400">{flag.score_reason}</span>
                </div>
                {flag.recommended_verification && (
                  <div className="mt-1 rounded border border-sky-500/20 bg-sky-500/5 px-2 py-1 text-sky-200">
                    <span className="font-semibold">Analyst Verification: </span>
                    {flag.recommended_verification}
                  </div>
                )}
              </div>
              <div className="rounded border border-slate-800/90 bg-slate-950/40 p-2.5">
                <div className="font-semibold text-slate-300">Potential Alternative (Non-Fraud) Explanations:</div>
                <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-400">
                  {flag.alternative_explanations_json.map((alt, idx) => (
                    <li key={idx}>{alt}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
