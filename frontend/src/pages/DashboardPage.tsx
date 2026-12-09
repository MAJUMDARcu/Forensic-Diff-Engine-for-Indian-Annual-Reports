import { useState } from 'react';
import { AlertTriangle, Building2, Database, FileText, Play, ShieldAlert, Upload } from 'lucide-react';
import type { AnnualReport, Company, DashboardStats } from '../types/api';
import { api } from '../services/api';
import { ScoreBadge } from '../components/ScoreBadge';

interface DashboardPageProps {
  stats: DashboardStats | null;
  companies: Company[];
  reports: AnnualReport[];
  onRefresh: () => Promise<void>;
  onSelectAnalysis: (id: number) => void;
}

export function DashboardPage({
  stats,
  companies,
  reports,
  onRefresh,
  onSelectAnalysis,
}: DashboardPageProps) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Quick company & PDF upload states
  const [newCompanyName, setNewCompanyName] = useState('');
  const [newCompanySector, setNewCompanySector] = useState('NBFC / Financial Services');
  const [selectedCompanyId, setSelectedCompanyId] = useState<number | ''>('');
  const [prevFY, setPrevFY] = useState('FY 2017-18');
  const [currFY, setCurrFY] = useState('FY 2018-19');
  const [prevFile, setPrevFile] = useState<File | null>(null);
  const [currFile, setCurrFile] = useState<File | null>(null);

  const handleSeedDemo = async () => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await api.seedDemo();
      await onRefresh();
      setMessage(`Loaded demonstration sample reports (analyses #${res.analysis_run_ids.join(', #')}).`);
      if (res.analysis_run_ids.length > 0) {
        onSelectAnalysis(res.analysis_run_ids[0]);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to seed demo dataset.');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCompanyName.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createCompany({
        name: newCompanyName.trim(),
        sector: newCompanySector.trim() || 'Unknown',
      });
      setSelectedCompanyId(created.id);
      setNewCompanyName('');
      await onRefresh();
      setMessage(`Added company "${created.name}".`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create company.');
    } finally {
      setBusy(false);
    }
  };

  const handleUploadAndCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    const cid = selectedCompanyId || companies[0]?.id;
    if (!cid || !prevFile || !currFile) {
      setError('Please select a company and both Previous & Current FY PDF annual reports.');
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const fd1 = new FormData();
      fd1.append('company_id', String(cid));
      fd1.append('fiscal_year', prevFY);
      fd1.append('file', prevFile);
      const r1 = await api.uploadReport(fd1);

      const fd2 = new FormData();
      fd2.append('company_id', String(cid));
      fd2.append('fiscal_year', currFY);
      fd2.append('file', currFile);
      const r2 = await api.uploadReport(fd2);

      const analysis = await api.compareReports({
        company_id: Number(cid),
        previous_report_id: r1.id,
        current_report_id: r2.id,
      });
      await onRefresh();
      setMessage(`Completed forensic comparison (#${analysis.id}) — Score ${analysis.overall_score.toFixed(1)}/100.`);
      onSelectAnalysis(analysis.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Upload or comparison failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="terminal-card p-4">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            <span>Companies Analyzed</span>
            <Building2 className="h-4 w-4 text-sky-400" />
          </div>
          <div className="mt-2 text-2xl font-bold mono-num text-white">
            {stats?.total_companies ?? 0}
          </div>
          <div className="mt-1 text-xs text-slate-400">{stats?.total_analyses ?? 0} YoY diff runs</div>
        </div>

        <div className="terminal-card p-4">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            <span>Annual Reports Processed</span>
            <FileText className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="mt-2 text-2xl font-bold mono-num text-white">
            {stats?.total_reports ?? 0}
          </div>
          <div className="mt-1 text-xs text-slate-400">{reports.length} stored PDF records</div>
        </div>

        <div className="terminal-card p-4">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            <span>High / Critical Flags</span>
            <ShieldAlert className="h-4 w-4 text-rose-400" />
          </div>
          <div className="mt-2 text-2xl font-bold mono-num text-rose-400">
            {stats?.high_risk_flags ?? 0}
          </div>
          <div className="mt-1 text-xs text-slate-400">Substantive elevated signals</div>
        </div>

        <div className="terminal-card p-4">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            <span>Moderate-Risk Flags</span>
            <AlertTriangle className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 text-2xl font-bold mono-num text-amber-300">
            {stats?.moderate_risk_flags ?? 0}
          </div>
          <div className="mt-1 text-xs text-slate-400">Analyst verification recommended</div>
        </div>
      </div>

      {message && (
        <div className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-sm text-emerald-300">
          {message}
        </div>
      )}
      {error && (
        <div className="rounded-md border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-sm text-rose-300">
          {error}
        </div>
      )}

      {/* Upload & Demo Action Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="terminal-card p-5 lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div>
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
                Upload Consecutive Annual Reports (PDF)
              </h2>
              <p className="mt-0.5 text-xs text-slate-400">
                Files validated via %PDF- signature & SHA-256 hash. Content treated as untrusted data.
              </p>
            </div>
            <Upload className="h-4 w-4 text-sky-400" />
          </div>

          <form onSubmit={handleUploadAndCompare} className="mt-4 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="sm:col-span-1">
                <label className="block text-xs text-slate-400">Company</label>
                <select
                  value={selectedCompanyId || companies[0]?.id || ''}
                  onChange={(e) => setSelectedCompanyId(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
                >
                  {companies.length === 0 && <option value="">Add a company first →</option>}
                  {companies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-400">Previous FY Label</label>
                <input
                  value={prevFY}
                  onChange={(e) => setPrevFY(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400">Current FY Label</label>
                <input
                  value={currFY}
                  onChange={(e) => setCurrFY(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded border border-dashed border-slate-700 bg-slate-950/60 p-3">
                <label className="block text-xs font-medium text-slate-300">
                  Previous Year PDF ({prevFY})
                </label>
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={(e) => setPrevFile(e.target.files?.[0] ?? null)}
                  className="mt-2 block w-full text-xs text-slate-400 file:mr-3 file:rounded file:border-0 file:bg-slate-800 file:px-2.5 file:py-1 file:text-xs file:text-slate-200"
                />
              </div>
              <div className="rounded border border-dashed border-slate-700 bg-slate-950/60 p-3">
                <label className="block text-xs font-medium text-slate-300">
                  Current Year PDF ({currFY})
                </label>
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  onChange={(e) => setCurrFile(e.target.files?.[0] ?? null)}
                  className="mt-2 block w-full text-xs text-slate-400 file:mr-3 file:rounded file:border-0 file:bg-slate-800 file:px-2.5 file:py-1 file:text-xs file:text-slate-200"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={busy || companies.length === 0}
              className="inline-flex items-center gap-2 rounded bg-sky-600 px-4 py-2 text-xs font-semibold uppercase tracking-wider text-white hover:bg-sky-500 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {busy ? 'Processing PDFs...' : 'Run Forensic Diff'}
            </button>
          </form>
        </div>

        {/* Quick Register Company + Seed Demo */}
        <div className="space-y-4">
          <div className="terminal-card p-5">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
              Register Entity
            </h2>
            <form onSubmit={handleCreateCompany} className="mt-3 space-y-2.5">
              <input
                placeholder="Company Name (e.g., DHFL)"
                value={newCompanyName}
                onChange={(e) => setNewCompanyName(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
              />
              <input
                placeholder="Sector (e.g., Housing Finance)"
                value={newCompanySector}
                onChange={(e) => setNewCompanySector(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
              />
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold uppercase tracking-wider text-slate-200 hover:bg-slate-700"
              >
                Add Company
              </button>
            </form>
          </div>

          <div className="terminal-card p-5">
            <div className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Database className="h-4 w-4 text-emerald-400" />
              <span>Demonstration Dataset</span>
            </div>
            <p className="mt-1.5 text-xs text-slate-400">
              Generates & ingests two pairs of clearly labeled sample Indian annual report PDFs (stressed HFC vs. healthy peer) to inspect all modules immediately.
            </p>
            <button
              type="button"
              onClick={handleSeedDemo}
              disabled={busy}
              className="mt-3 w-full rounded bg-emerald-600/90 px-3 py-2 text-xs font-semibold uppercase tracking-wider text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              {busy ? 'Seeding...' : 'Load Sample Demo PDFs'}
            </button>
          </div>
        </div>
      </div>

      {/* Recent Analyses Table */}
      <div className="terminal-card overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
            Recent Forensic Comparisons
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-950/70 text-xs uppercase text-slate-400">
              <tr>
                <th className="px-5 py-3">Company</th>
                <th className="px-4 py-3">Comparison Window</th>
                <th className="px-4 py-3">Warning Score</th>
                <th className="px-4 py-3">Flags (High)</th>
                <th className="px-4 py-3">Extraction</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {(!stats || stats.recent_analyses.length === 0) && (
                <tr>
                  <td colSpan={6} className="px-5 py-8 text-center text-xs text-slate-400">
                    No analyses run yet. Upload two annual report PDFs or click &ldquo;Load Sample Demo PDFs&rdquo;.
                  </td>
                </tr>
              )}
              {stats?.recent_analyses.map((run) => (
                <tr key={run.id} className="hover:bg-slate-800/40">
                  <td className="px-5 py-3 font-medium text-slate-100">{run.company_name}</td>
                  <td className="px-4 py-3 text-xs text-slate-300">
                    {run.previous_fiscal_year} → {run.current_fiscal_year}
                  </td>
                  <td className="px-4 py-3">
                    <ScoreBadge score={run.overall_score} />
                  </td>
                  <td className="px-4 py-3 text-xs mono-num text-slate-300">
                    {run.flag_count} ({run.high_risk_flag_count} high)
                  </td>
                  <td className="px-4 py-3 text-xs mono-num text-slate-300">
                    {(run.extraction_confidence * 100).toFixed(0)}%
                  </td>
                  <td className="px-4 py-3 text-right">
                    <button
                      onClick={() => onSelectAnalysis(run.id)}
                      className="rounded border border-sky-500/40 bg-sky-500/10 px-2.5 py-1 text-xs font-medium text-sky-300 hover:bg-sky-500/20"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
