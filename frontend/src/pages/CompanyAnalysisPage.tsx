import type { AnalysisDetail } from '../types/api';
import { CategoryBreakdownChart } from '../components/CategoryRadarChart';
import { ScoreBadge } from '../components/ScoreBadge';
import { AlertCircle, CheckCircle2, Info } from 'lucide-react';

export function CompanyAnalysisPage({ analysis }: { analysis: AnalysisDetail | null }) {
  if (!analysis) {
    return (
      <div className="terminal-card p-8 text-center text-sm text-slate-400">
        Select an analysis run from the Dashboard to view company scoring details.
      </div>
    );
  }

  const mc = analysis.model_comparison_json;

  return (
    <div className="space-y-6">
      {/* Header Summary */}
      <div className="terminal-card p-5">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
          <div>
            <div className="text-xs uppercase tracking-wider text-sky-400">
              Company Forensic Assessment
            </div>
            <h1 className="mt-1 text-xl font-bold text-white">{analysis.company_name}</h1>
            <p className="mt-1 text-xs text-slate-400">
              Period Compared: <span className="text-slate-200">{analysis.previous_fiscal_year}</span> vs{' '}
              <span className="text-slate-200">{analysis.current_fiscal_year}</span> · Extraction Confidence:{' '}
              <span className="mono-num text-slate-200">{(analysis.extraction_confidence * 100).toFixed(0)}%</span>
            </p>
          </div>
          <div className="flex flex-col items-start md:items-end">
            <ScoreBadge score={analysis.overall_score} size="lg" />
            <span className="mt-1.5 text-xs font-medium text-slate-300">{analysis.risk_band}</span>
          </div>
        </div>

        <div className="mt-4 flex items-start gap-2 rounded border border-slate-800 bg-slate-950/70 p-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
          <span>{analysis.summary}</span>
        </div>

        {analysis.is_low_quality_warning && (
          <div className="mt-3 flex items-center gap-2 rounded border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-300">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>
              Low PDF extraction quality detected on one or more pages. Missing sections were suppressed from diff penalties to prevent false evidence.
            </span>
          </div>
        )}
      </div>

      {/* Category Scores & Model Comparison */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="terminal-card p-5 lg:col-span-2">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Category-Wise Warning Concentration (0–100)
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Weighted contribution: Auditor 25%, Related Party 15%, Accounting Policies 15%, Contingent 15%, Language 15%, Ratios+ML 15%.
          </p>
          <div className="mt-4">
            <CategoryBreakdownChart scores={analysis.category_scores_json} />
          </div>
        </div>

        <div className="terminal-card p-5">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Detection Method Comparison
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Signal intensity by analytical paradigm for this company pair.
          </p>
          <div className="mt-4 space-y-3 text-sm">
            {[
              { label: 'Rule-Based Forensic Score', val: mc.rule_based_score },
              { label: 'NLP / Semantic Score', val: mc.nlp_based_score },
              { label: 'Isolation Forest ML Score', val: mc.ml_anomaly_score },
              { label: 'Combined Weighted Score', val: mc.combined_score, highlight: true },
            ].map((item) => (
              <div
                key={item.label}
                className={`flex items-center justify-between rounded border px-3 py-2 ${
                  item.highlight
                    ? 'border-sky-500/40 bg-sky-500/10 text-white'
                    : 'border-slate-800 bg-slate-950/60 text-slate-300'
                }`}
              >
                <span className="text-xs font-medium">{item.label}</span>
                <span className="font-semibold mono-num">{Number(item.val ?? 0).toFixed(1)}</span>
              </div>
            ))}
          </div>

          <div className="mt-5 rounded border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-400">
            <div className="flex items-center gap-1.5 font-semibold text-slate-300">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
              Interpretation Guardrail
            </div>
            <p className="mt-1">
              Scores indicate density of risk/policy/ratio changes relative to prior year. They do not measure probability of fraud.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
