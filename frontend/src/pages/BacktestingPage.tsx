import { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import type { BacktestReport } from '../types/api';
import { api } from '../services/api';
import { ScoreBadge } from '../components/ScoreBadge';

export function BacktestingPage() {
  const [report, setReport] = useState<BacktestReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadBacktest = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.runBacktest();
      setReport(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to run historical backtest.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadBacktest();
  }, []);

  if (loading && !report) {
    return (
      <div className="terminal-card p-8 text-center text-sm text-slate-400">
        Running chronological Leave-One-Company-Out backtesting...
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-300">
        {error}
      </div>
    );
  }

  if (!report) return null;

  const chartData = report.cases.map((c) => ({
    name: c.company.split(' (')[0],
    Score: c.combined_score,
    isDistressed: c.is_distressed,
  }));

  return (
    <div className="space-y-6">
      {/* Statistical Caveat & Protocol Banner */}
      <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold uppercase tracking-wider">
            <AlertTriangle className="h-4 w-4 text-amber-400" />
            <span>Chronological Validation Protocol & Small-Sample Disclosure</span>
          </div>
          <button
            onClick={() => void loadBacktest()}
            className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-slate-900 px-2.5 py-1 text-[11px] text-amber-200 hover:bg-slate-800"
          >
            <RefreshCw className="h-3 w-3" />
            Re-run
          </button>
        </div>
        <p className="mt-1.5 text-amber-100/90">{report.validation_protocol}</p>
        <p className="mt-1 text-amber-200/80">{report.statistical_caveat}</p>
      </div>

      {/* Summary KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-5">
        <div className="terminal-card p-4">
          <div className="text-xs uppercase text-slate-400">LOCO Pre-Event Sample</div>
          <div className="mt-1 text-xl font-bold mono-num text-white">
            {report.distressed_count} Distressed / {report.healthy_peer_count} Peers
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            {report.authentic_pdf_count ?? 0} authentic · {report.excerpt_benchmark_count ?? 0} excerpts
          </div>
        </div>
        <div className="terminal-card p-4">
          <div className="text-xs uppercase text-slate-400">Mean Pre-Event Lead Time</div>
          <div className="mt-1 text-xl font-bold mono-num text-sky-400">
            {report.average_lead_time_months ?? 'N/A'} mos
          </div>
        </div>
        <div className="terminal-card p-4">
          <div className="text-xs uppercase text-slate-400">Combined F1 (Threshold 40)</div>
          <div className="mt-1 text-xl font-bold mono-num text-emerald-400">
            {report.model_ablation.combined_model?.f1_score.toFixed(2)}
          </div>
        </div>
        <div className="terminal-card p-4">
          <div className="text-xs uppercase text-slate-400">Combined ROC-AUC</div>
          <div className="mt-1 text-xl font-bold mono-num text-slate-100">
            {report.model_ablation.combined_model?.roc_auc?.toFixed(3) ?? 'N/A'}
          </div>
        </div>
        <div className="terminal-card p-4">
          <div className="text-xs uppercase text-slate-400">Authentic Ground-Truth Acc.</div>
          <div className="mt-1 text-xl font-bold mono-num text-emerald-300">
            {report.extraction_benchmark_summary?.verified_ratio_accuracy != null
              ? `${(report.extraction_benchmark_summary.verified_ratio_accuracy * 100).toFixed(0)}%`
              : 'N/A'}
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            Latency: {report.processing_latency_ms?.toFixed(1) ?? '0'} ms
          </div>
        </div>
      </div>

      {/* Distressed vs Healthy Peer Score Chart */}
      <div className="terminal-card p-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
          Historical Cases vs. Healthy Sector Peers (Pre-Event Warning Scores)
        </h2>
        <p className="mt-0.5 text-xs text-slate-400">
          Orange bars = historical distressed cases scored strictly before event date; Blue bars = healthy matched peers. Dashed line = provisional 40-pt threshold.
        </p>
        <div className="mt-4 h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 10, right: 20, left: 0, bottom: 38 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="name" stroke="#94a3b8" fontSize={10} angle={-22} textAnchor="end" height={60} />
              <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0f172a',
                  borderColor: '#334155',
                  color: '#f8fafc',
                  fontSize: '12px',
                }}
              />
              <ReferenceLine y={40} stroke="#f59e0b" strokeDasharray="4 4" />
              <Bar dataKey="Score" radius={[4, 4, 0, 0]}>
                {chartData.map((entry, idx) => (
                  <Cell key={idx} fill={entry.isDistressed ? '#f97316' : '#38bdf8'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Model Ablation Table */}
      <div className="terminal-card overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Model Evaluation & Ablation Comparison (Threshold = 40.0)
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 uppercase text-slate-400">
              <tr>
                <th className="px-4 py-3">Model Configuration</th>
                <th className="px-3 py-3 text-right">Precision</th>
                <th className="px-3 py-3 text-right">Recall</th>
                <th className="px-3 py-3 text-right">F1 Score</th>
                <th className="px-3 py-3 text-right">FPR</th>
                <th className="px-3 py-3 text-right">FNR</th>
                <th className="px-3 py-3 text-right">ROC-AUC</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {Object.entries(report.model_ablation).map(([modelName, m]) => (
                <tr key={modelName} className="hover:bg-slate-800/30">
                  <td className="px-4 py-2.5 font-semibold text-slate-200">
                    {modelName.replace(/_/g, ' ').toUpperCase()}
                  </td>
                  <td className="px-3 py-2.5 text-right mono-num">{m.precision.toFixed(3)}</td>
                  <td className="px-3 py-2.5 text-right mono-num">{m.recall.toFixed(3)}</td>
                  <td className="px-3 py-2.5 text-right mono-num font-semibold text-sky-300">
                    {m.f1_score.toFixed(3)}
                  </td>
                  <td className="px-3 py-2.5 text-right mono-num text-amber-300">
                    {m.false_positive_rate.toFixed(3)}
                  </td>
                  <td className="px-3 py-2.5 text-right mono-num text-rose-300">
                    {m.false_negative_rate.toFixed(3)}
                  </td>
                  <td className="px-3 py-2.5 text-right mono-num">
                    {m.roc_auc !== null ? m.roc_auc.toFixed(3) : 'N/A'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Case-by-case Timeline & False-Positive Audit */}
      <div className="terminal-card overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Case Timeline, Peer Cohort & False-Positive Analysis
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/70 uppercase text-slate-400">
              <tr>
                <th className="px-4 py-3">Company</th>
                <th className="px-3 py-3">Classification</th>
                <th className="px-3 py-3">Window</th>
                <th className="px-3 py-3">Report Pair</th>
                <th className="px-3 py-3">Pub → Event</th>
                <th className="px-3 py-3">Lead</th>
                <th className="px-3 py-3">Combined</th>
                <th className="px-3 py-3">Source Mode</th>
                <th className="px-4 py-3">Forensic Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {report.cases.map((c) => (
                <tr key={c.company} className="hover:bg-slate-800/30">
                  <td className="px-4 py-2.5 font-medium text-slate-100">{c.company}</td>
                  <td className="px-3 py-2.5">
                    <span
                      className={`rounded px-2 py-0.5 text-[10px] uppercase ${
                        c.is_distressed
                          ? 'bg-orange-500/20 text-orange-300'
                          : 'bg-emerald-500/20 text-emerald-300'
                      }`}
                    >
                      {c.distress_category.replace(/_/g, ' ')}
                    </span>
                  </td>
                  <td className="px-3 py-2.5 text-[10px] uppercase text-sky-300">
                    {(c.detection_window ?? 'pre_distress').replace(/_/g, ' ')}
                  </td>
                  <td className="px-3 py-2.5 text-slate-300">{c.comparison_pair}</td>
                  <td className="px-3 py-2.5 mono-num text-slate-400">
                    {c.publication_date} → {c.event_date ?? 'No Event'}
                  </td>
                  <td className="px-3 py-2.5 mono-num text-sky-300">
                    {c.lead_time_months !== null ? `${c.lead_time_months}m` : '—'}
                  </td>
                  <td className="px-3 py-2.5">
                    <ScoreBadge score={c.combined_score} />
                  </td>
                  <td className="px-3 py-2.5 text-[11px]">
                    <span
                      className={`rounded px-1.5 py-0.5 ${
                        c.data_source === 'authentic_pdf'
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : 'bg-slate-800 text-slate-300'
                      }`}
                    >
                      {c.data_source === 'authentic_pdf' ? 'Authentic PDF' : 'Benchmark Excerpt'}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-slate-400">{c.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Authentic Real-World vs Synthetic Separation */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="terminal-card p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-emerald-300">
              Authentic Real-World Evaluations (DB)
            </h2>
            <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold uppercase text-emerald-300">
              Authentic PDF
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Post-distress confirmation runs are logged separately from pre-distress early-warning claims to prevent look-ahead bias.
          </p>
          <div className="mt-3 space-y-3 text-xs">
            {(!report.authentic_real_world_cases || report.authentic_real_world_cases.length === 0) && (
              <div className="rounded border border-slate-800 bg-slate-950/60 p-3 text-slate-400">
                No authentic non-demo corporate runs stored yet.
              </div>
            )}
            {report.authentic_real_world_cases?.map((ac) => (
              <div key={ac.analysis_id} className="rounded border border-slate-800 bg-slate-950/70 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold text-white">
                      {ac.company} (#{ac.analysis_id})
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {ac.comparison_pair} · Window:{' '}
                      <span className="text-amber-300">{ac.detection_window.replace(/_/g, ' ')}</span>
                    </div>
                  </div>
                  <ScoreBadge score={ac.overall_score} />
                </div>
                <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-slate-300">
                  <span>Coverage: {(ac.financial_data_coverage * 100).toFixed(0)}%</span>
                  <span>Confidence: {(ac.financial_extraction_confidence * 100).toFixed(0)}%</span>
                  {ac.ratio_calculation_accuracy != null && (
                    <span className="text-emerald-300">
                      Verified Ratio Accuracy: {(ac.ratio_calculation_accuracy * 100).toFixed(0)}%
                    </span>
                  )}
                </div>
                <p className="mt-1.5 text-[11px] text-slate-400">{ac.notes}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="terminal-card p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
              Synthetic Demonstration Separability
            </h2>
            <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] font-semibold uppercase text-slate-300">
              Synthetic Demo
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Sample PDFs generated for regression testing — separated strictly from real-world empirical findings.
          </p>
          <div className="mt-3 space-y-2 text-xs">
            {(!report.synthetic_demo_cases || report.synthetic_demo_cases.length === 0) && (
              <div className="rounded border border-slate-800 bg-slate-950/60 p-3 text-slate-400">
                No synthetic demo runs in current database.
              </div>
            )}
            {report.synthetic_demo_cases?.map((sc) => (
              <div key={sc.analysis_id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 p-2.5">
                <div>
                  <div className="font-medium text-slate-200">{sc.company}</div>
                  <div className="text-[11px] text-slate-400">
                    {sc.comparison_pair} · Coverage {(sc.financial_data_coverage * 100).toFixed(0)}%
                  </div>
                </div>
                <ScoreBadge score={sc.overall_score} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
