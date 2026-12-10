import { useEffect, useMemo, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { AnalysisDetail, AnalysisSummary, Company, SectorProfile } from '../types/api';
import { api } from '../services/api';
import { CategoryBreakdownChart } from '../components/CategoryRadarChart';
import { ScoreBadge } from '../components/ScoreBadge';
import { AlertCircle, CheckCircle2, Download, Info, ShieldCheck } from 'lucide-react';

interface CompanyAnalysisPageProps {
  analysis: AnalysisDetail | null;
  companies: Company[];
  allAnalyses: AnalysisSummary[];
  onRefresh: () => Promise<void>;
  onSelectAnalysis: (id: number) => void;
}

export function CompanyAnalysisPage({
  analysis,
  companies,
  allAnalyses,
  onRefresh,
  onSelectAnalysis,
}: CompanyAnalysisPageProps) {
  const [sectors, setSectors] = useState<SectorProfile[]>([]);
  const [selectedSector, setSelectedSector] = useState('');
  const [sectorBusy, setSectorBusy] = useState(false);
  const [sectorNote, setSectorNote] = useState<string | null>(null);

  useEffect(() => {
    void api
      .listSectors()
      .then(setSectors)
      .catch(() => setSectors([]));
  }, []);

  const company = useMemo(
    () => companies.find((c) => c.id === analysis?.company_id) ?? null,
    [companies, analysis?.company_id]
  );

  useEffect(() => {
    if (company?.sector) {
      setSelectedSector(company.sector);
    }
  }, [company?.sector]);

  const companyTrend = useMemo(() => {
    if (!analysis) return [];
    const seenPairs = new Map<string, AnalysisSummary>();
    for (const run of allAnalyses) {
      if (run.company_id !== analysis.company_id) continue;
      const pairKey = `${run.previous_fiscal_year}->${run.current_fiscal_year}`;
      if (!seenPairs.has(pairKey)) {
        seenPairs.set(pairKey, run);
      }
    }
    return Array.from(seenPairs.values())
      .sort((a, b) => a.current_fiscal_year.localeCompare(b.current_fiscal_year))
      .map((r) => ({
        id: r.id,
        window: `${r.previous_fiscal_year.replace('FY ', '')} → ${r.current_fiscal_year.replace('FY ', '')}`,
        Score: Number(r.overall_score.toFixed(1)),
        Coverage: Number(((r.financial_data_coverage ?? 0) * 100).toFixed(0)),
      }));
  }, [allAnalyses, analysis]);

  if (!analysis) {
    return (
      <div className="terminal-card p-8 text-center text-sm text-slate-400">
        Select an analysis run from the Dashboard to view company scoring details.
      </div>
    );
  }

  const mc = analysis.model_comparison_json;
  const riskDims = mc.risk_dimensions ?? {};
  const mlDetails = mc.ml_details ?? {};
  const prevTableConf = mlDetails.table_confidences_prev ?? {};
  const currTableConf = mlDetails.table_confidences_curr ?? {};

  const handleConfirmSector = async () => {
    if (!selectedSector) return;
    setSectorBusy(true);
    setSectorNote(null);
    try {
      await api.updateCompanySector(analysis.company_id, { sector: selectedSector });
      await onRefresh();
      setSectorNote(`Sector updated to "${selectedSector}". Re-run comparison from Dashboard to apply new thresholds.`);
    } catch (e) {
      setSectorNote(e instanceof Error ? e.message : 'Failed to update company sector.');
    } finally {
      setSectorBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Summary */}
      <div className="terminal-card p-5">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-start">
          <div>
            <div className="text-xs uppercase tracking-wider text-sky-400">
              Company Forensic Assessment
            </div>
            <h1 className="mt-1 text-xl font-bold text-white">{analysis.company_name}</h1>
            <p className="mt-1 text-xs text-slate-400">
              Period Compared: <span className="text-slate-200">{analysis.previous_fiscal_year}</span> vs{' '}
              <span className="text-slate-200">{analysis.current_fiscal_year}</span> · Sector Profile:{' '}
              <span className="rounded bg-slate-800 px-1.5 py-0.5 font-medium text-sky-300">
                {analysis.sector_profile_used}
              </span>
              {mlDetails.sector_regulatory_framework && (
                <span className="ml-2 text-slate-400">({mlDetails.sector_regulatory_framework})</span>
              )}
            </p>
            <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-300">
              {company?.cin && (
                <span className="rounded border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono">
                  CIN: {company.cin}
                </span>
              )}
              {company?.bse_code && (
                <span className="rounded border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono">
                  BSE: {company.bse_code}
                </span>
              )}
              {company?.nse_symbol && (
                <span className="rounded border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono">
                  NSE: {company.nse_symbol}
                </span>
              )}
              {company && (
                <span className="rounded border border-slate-700 bg-slate-950 px-2 py-0.5">
                  Sector Match:{' '}
                  {company.industry_auto_detected
                    ? `Auto (${(company.sector_confidence * 100).toFixed(0)}%)`
                    : 'Confirmed'}
                </span>
              )}
            </div>
            <div className="mt-2 flex flex-wrap gap-3 text-xs text-slate-400">
              <span>
                Overall Extraction Confidence:{' '}
                <span className="mono-num font-semibold text-slate-200">
                  {(analysis.extraction_confidence * 100).toFixed(0)}%
                </span>
              </span>
              <span>
                Financial Data Coverage:{' '}
                <span className="mono-num font-semibold text-emerald-300">
                  {((analysis.financial_data_coverage ?? 0) * 100).toFixed(0)}%
                </span>
              </span>
              <span>
                Financial Statement Confidence:{' '}
                <span className="mono-num font-semibold text-sky-300">
                  {((analysis.financial_extraction_confidence ?? 0) * 100).toFixed(0)}%
                </span>
              </span>
            </div>
          </div>

          <div className="flex flex-col items-start gap-2 md:items-end">
            <ScoreBadge score={analysis.overall_score} size="lg" />
            <span className="text-xs font-medium text-slate-300">{analysis.risk_band}</span>
            <div className="flex flex-wrap gap-1.5">
              {(['markdown', 'html', 'json'] as const).map((fmt) => (
                <a
                  key={fmt}
                  href={api.getAnalysisExportUrl(analysis.id, fmt)}
                  download
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] font-medium uppercase text-slate-200 hover:border-sky-500/50 hover:text-sky-300"
                >
                  <Download className="h-3 w-3" />
                  {fmt}
                </a>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-4 flex items-start gap-2 rounded border border-slate-800 bg-slate-950/70 p-3 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
          <span>{analysis.summary}</span>
        </div>

        {(mlDetails.sector_requires_confirmation || sectors.length > 0) && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded border border-slate-800 bg-slate-950/60 p-3 text-xs">
            <div className="text-slate-300">
              <span className="font-semibold text-sky-300">Sector Profile Confirmation: </span>
              {mlDetails.sector_requires_confirmation
                ? 'Industry confidence is moderate or General Corporate fallback was used — confirm exact sector below:'
                : 'Override sector classification if entity spans specialized RBI/IRDAI regulations:'}
            </div>
            <div className="flex items-center gap-2">
              <select
                value={selectedSector}
                onChange={(e) => setSelectedSector(e.target.value)}
                className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100"
              >
                {sectors.map((s) => (
                  <option key={s.sector_key} value={s.display_name}>
                    {s.display_name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => void handleConfirmSector()}
                disabled={sectorBusy}
                className="inline-flex items-center gap-1 rounded border border-sky-500/40 bg-sky-500/15 px-2.5 py-1 text-xs font-medium text-sky-200 hover:bg-sky-500/25 disabled:opacity-50"
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                Confirm Sector
              </button>
            </div>
            {sectorNote && <div className="w-full text-[11px] text-emerald-300">{sectorNote}</div>}
          </div>
        )}

        {(analysis.insufficient_evidence_categories?.length ?? 0) > 0 && (
          <div className="mt-3 flex items-start gap-2 rounded border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <span>
              <strong>Insufficient Evidence Protection Active:</strong> Category{' '}
              <span className="font-mono text-amber-100">
                {analysis.insufficient_evidence_categories.join(', ')}
              </span>{' '}
              had low extraction coverage or confidence and was prevented from skewing the forensic risk score. Inspect Financial Data Coverage in Forensic Comparison.
            </span>
          </div>
        )}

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

      {/* 5 Risk Dimensions & Sector Warning Indicators */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="terminal-card p-5">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Disentangled Risk Dimensions (0–100)
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Separates financial distress signals from governance, accounting, regulatory, and disclosure transparency changes.
          </p>
          <div className="mt-4 space-y-3 text-xs">
            {[
              { key: 'financial_distress', label: 'Financial Distress Risk', color: 'bg-rose-500' },
              { key: 'governance', label: 'Corporate Governance Risk', color: 'bg-orange-500' },
              { key: 'accounting', label: 'Accounting Policy & Practice Risk', color: 'bg-amber-400' },
              { key: 'regulatory', label: 'Regulatory & Compliance Risk', color: 'bg-sky-400' },
              { key: 'disclosure', label: 'Disclosure Transparency Risk', color: 'bg-indigo-400' },
            ].map((dim) => {
              const v = Number(riskDims[dim.key] ?? 0);
              return (
                <div key={dim.key}>
                  <div className="flex justify-between text-slate-300">
                    <span>{dim.label}</span>
                    <span className="mono-num font-semibold">{v.toFixed(1)}</span>
                  </div>
                  <div className="mt-1 h-2 w-full overflow-hidden rounded bg-slate-800">
                    <div className={`h-full ${dim.color}`} style={{ width: `${Math.min(100, v)}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="terminal-card p-5">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Sector-Specific Forensic Indicators &amp; Extraction Telemetry
          </h2>
          {mlDetails.sector_warning_indicators && mlDetails.sector_warning_indicators.length > 0 && (
            <ul className="mt-3 list-disc space-y-1 pl-4 text-xs text-slate-300">
              {mlDetails.sector_warning_indicators.map((ind, idx) => (
                <li key={idx}>{ind}</li>
              ))}
            </ul>
          )}
          <div className="mt-4 grid grid-cols-2 gap-2 text-[11px]">
            <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
              <div className="font-semibold text-slate-300">Prev Statement Confidence</div>
              {Object.entries(prevTableConf).length === 0 ? (
                <div className="mt-1 text-slate-500">N/A</div>
              ) : (
                Object.entries(prevTableConf).map(([k, v]) => (
                  <div key={k} className="mt-0.5 flex justify-between text-slate-400">
                    <span>{k}</span>
                    <span className="mono-num text-slate-200">{(Number(v) * 100).toFixed(0)}%</span>
                  </div>
                ))
              )}
            </div>
            <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
              <div className="font-semibold text-slate-300">Curr Statement Confidence</div>
              {Object.entries(currTableConf).length === 0 ? (
                <div className="mt-1 text-slate-500">N/A</div>
              ) : (
                Object.entries(currTableConf).map(([k, v]) => (
                  <div key={k} className="mt-0.5 flex justify-between text-slate-400">
                    <span>{k}</span>
                    <span className="mono-num text-slate-200">{(Number(v) * 100).toFixed(0)}%</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Multi-Year Risk Trend Chart */}
      {companyTrend.length > 0 && (
        <div className="terminal-card p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
                Historical Risk Trend ({analysis.company_name})
              </h2>
              <p className="mt-0.5 text-xs text-slate-400">
                Deduplicated latest forensic run per FY comparison pair.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {companyTrend.map((pt) => (
                <button
                  key={pt.id}
                  type="button"
                  onClick={() => onSelectAnalysis(pt.id)}
                  className={`rounded border px-2 py-0.5 text-[11px] ${
                    pt.id === analysis.id
                      ? 'border-sky-400 bg-sky-500/20 text-sky-200'
                      : 'border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  #{pt.id} ({pt.window})
                </button>
              ))}
            </div>
          </div>
          <div className="mt-4 h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={companyTrend} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="window" stroke="#94a3b8" fontSize={11} />
                <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: '#334155',
                    color: '#f8fafc',
                    fontSize: '12px',
                  }}
                />
                <Line type="monotone" dataKey="Score" stroke="#38bdf8" strokeWidth={2.5} dot={{ r: 4 }} />
                <Line type="monotone" dataKey="Coverage" stroke="#10b981" strokeWidth={1.5} strokeDasharray="4 4" />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}
