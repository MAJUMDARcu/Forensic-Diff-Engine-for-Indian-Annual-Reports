import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  Database,
  FileText,
  GitCompare,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Upload,
} from 'lucide-react';
import type {
  AnalysisDetail,
  AnnualReport,
  Company,
  ComparisonJob,
  DashboardStats,
  DuplicateReportDetail,
  UploadJob,
} from '../types/api';
import { ApiRequestError, api } from '../services/api';
import { ScoreBadge } from '../components/ScoreBadge';

interface DashboardPageProps {
  stats: DashboardStats | null;
  companies: Company[];
  reports: AnnualReport[];
  onRefresh: () => Promise<void>;
  onSelectAnalysis: (id: number) => void;
}

const STORAGE_KEY = 'forensic_selected_company_id';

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
  const [duplicateInfo, setDuplicateInfo] = useState<DuplicateReportDetail | null>(null);

  // Explicit company selection (never silently fall back to companies[0])
  const [selectedCompanyId, setSelectedCompanyId] = useState<number | ''>(() => {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved && /^\d+$/.test(saved) ? Number(saved) : '';
  });

  // Mode toggle: reuse existing reports vs upload new PDFs
  const [mode, setMode] = useState<'existing' | 'upload'>('existing');
  const [existingPrevReportId, setExistingPrevReportId] = useState<number | ''>('');
  const [existingCurrReportId, setExistingCurrReportId] = useState<number | ''>('');

  // Quick company registration states
  const [newCompanyName, setNewCompanyName] = useState('');
  const [newCompanySector, setNewCompanySector] = useState('');
  const [newBseCode, setNewBseCode] = useState('');
  const [newNseSymbol, setNewNseSymbol] = useState('');

  // Upload states
  const [prevFY, setPrevFY] = useState('FY 2017-18');
  const [currFY, setCurrFY] = useState('FY 2018-19');
  const [prevFile, setPrevFile] = useState<File | null>(null);
  const [currFile, setCurrFile] = useState<File | null>(null);
  const [autoIdentifyCompany, setAutoIdentifyCompany] = useState(true);
  const [activeJob, setActiveJob] = useState<UploadJob | null>(null);
  const [activeCompareJob, setActiveCompareJob] = useState<ComparisonJob | null>(null);

  // Keep selectedCompanyId valid against loaded companies
  useEffect(() => {
    if (selectedCompanyId !== '' && companies.length > 0) {
      const exists = companies.some((c) => c.id === selectedCompanyId);
      if (!exists) {
        setSelectedCompanyId('');
        localStorage.removeItem(STORAGE_KEY);
      }
    }
  }, [companies, selectedCompanyId]);

  const handleCompanySelect = (val: string) => {
    const next = val ? Number(val) : '';
    setSelectedCompanyId(next);
    setExistingPrevReportId('');
    setExistingCurrReportId('');
    setDuplicateInfo(null);
    if (next !== '') {
      localStorage.setItem(STORAGE_KEY, String(next));
    } else {
      localStorage.removeItem(STORAGE_KEY);
    }
  };

  const selectedCompany = useMemo(
    () => companies.find((c) => c.id === selectedCompanyId) ?? null,
    [companies, selectedCompanyId]
  );

  const companyReports = useMemo(() => {
    if (selectedCompanyId === '') return [];
    return reports
      .filter((r) => r.company_id === selectedCompanyId)
      .sort((a, b) => a.fiscal_year.localeCompare(b.fiscal_year) || a.id - b.id);
  }, [reports, selectedCompanyId]);

  // Auto-populate prev/curr existing report selectors when a company has >= 2 reports
  useEffect(() => {
    if (companyReports.length >= 2) {
      if (
        existingPrevReportId === '' ||
        !companyReports.some((r) => r.id === existingPrevReportId)
      ) {
        setExistingPrevReportId(companyReports[0].id);
      }
      if (
        existingCurrReportId === '' ||
        !companyReports.some((r) => r.id === existingCurrReportId)
      ) {
        setExistingCurrReportId(companyReports[companyReports.length - 1].id);
      }
    } else if (companyReports.length === 1) {
      setExistingPrevReportId(companyReports[0].id);
      setExistingCurrReportId('');
    }
  }, [companyReports, existingPrevReportId, existingCurrReportId]);

  const handleSeedDemo = async () => {
    setBusy(true);
    setError(null);
    setDuplicateInfo(null);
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
    if (!newCompanyName.trim()) {
      setError('Company name is required.');
      return;
    }
    setBusy(true);
    setError(null);
    setDuplicateInfo(null);
    try {
      const created = await api.createCompany({
        name: newCompanyName.trim(),
        sector: newCompanySector.trim() || 'Unknown',
        bse_code: newBseCode.trim() || undefined,
        nse_symbol: newNseSymbol.trim() || undefined,
      });
      await onRefresh();
      handleCompanySelect(String(created.id));
      setNewCompanyName('');
      setNewCompanySector('');
      setNewBseCode('');
      setNewNseSymbol('');
      setMessage(`Registered and selected "${created.name}" (ID ${created.id}).`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create company.');
    } finally {
      setBusy(false);
    }
  };

  const pollCompareJob = async (initialJob: ComparisonJob): Promise<AnalysisDetail> => {
    let job = initialJob;
    setActiveCompareJob(job);
    while (job.status === 'queued' || job.status === 'processing') {
      await new Promise((r) => setTimeout(r, 450));
      job = await api.getCompareJob(job.id);
      setActiveCompareJob(job);
    }
    if (job.status === 'cancelled') {
      throw new Error('Forensic comparison cancelled by user.');
    }
    if (job.status === 'failed' || !job.analysis_run_id) {
      throw new Error(job.error_message || `Async comparison failed at stage: ${job.stage_message}`);
    }
    return api.getAnalysis(job.analysis_run_id);
  };

  const handleCancelCompareJob = async () => {
    if (!activeCompareJob) return;
    try {
      const updated = await api.cancelCompareJob(activeCompareJob.id);
      setActiveCompareJob(updated);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to cancel comparison.');
    }
  };

  const handleRetryCompareJob = async () => {
    if (!activeCompareJob) return;
    setBusy(true);
    setError(null);
    try {
      const retried = await api.retryCompareJob(activeCompareJob.id);
      const analysis = await pollCompareJob(retried);
      await onRefresh();
      setActiveCompareJob(null);
      setMessage(
        `Recovered comparison (#${analysis.id}) for ${analysis.company_name} — Score ${analysis.overall_score.toFixed(1)}/100.`
      );
      onSelectAnalysis(analysis.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Retry comparison failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleCompareExisting = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedCompanyId === '' || existingPrevReportId === '' || existingCurrReportId === '') {
      setError('Select a company and two distinct stored annual reports to compare.');
      return;
    }
    if (existingPrevReportId === existingCurrReportId) {
      setError('Previous and Current reports must be different.');
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const job = await api.compareReportsAsync({
        company_id: Number(selectedCompanyId),
        previous_report_id: Number(existingPrevReportId),
        current_report_id: Number(existingCurrReportId),
      });
      const analysis = await pollCompareJob(job);
      await onRefresh();
      setActiveCompareJob(null);
      setMessage(
        `Completed comparison (#${analysis.id}) for ${analysis.company_name} — Score ${analysis.overall_score.toFixed(1)}/100.`
      );
      onSelectAnalysis(analysis.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Comparison failed.');
    } finally {
      setBusy(false);
    }
  };

  const pollUploadJob = async (initialJob: UploadJob): Promise<UploadJob> => {
    let job = initialJob;
    setActiveJob(job);
    while (job.status === 'queued' || job.status === 'processing') {
      await new Promise((r) => setTimeout(r, 450));
      job = await api.getUploadJob(job.id);
      setActiveJob(job);
    }
    if (job.status === 'failed') {
      throw new Error(job.error_message || `Async PDF upload failed at stage: ${job.stage_message}`);
    }
    return job;
  };

  const uploadOrReuseSlot = async (
    cid: number | '',
    fy: string,
    file: File | null,
    reusedId: number | ''
  ): Promise<{ reportId: number; resolvedCompanyId: number }> => {
    if (file) {
      const fd = new FormData();
      if (cid !== '') {
        fd.append('company_id', String(cid));
      }
      fd.append('fiscal_year', fy);
      fd.append('auto_create_company', cid === '' || autoIdentifyCompany ? 'true' : 'false');
      fd.append('file', file);
      const initialJob = await api.uploadReportAsync(fd);
      const finished = await pollUploadJob(initialJob);
      if (!finished.report_id || !finished.company_id) {
        throw new Error('Upload job finished without assigning a report or company ID.');
      }
      return { reportId: finished.report_id, resolvedCompanyId: finished.company_id };
    }
    if (reusedId !== '' && cid !== '') {
      return { reportId: Number(reusedId), resolvedCompanyId: Number(cid) };
    }
    throw new Error(`Provide a PDF upload or select an existing stored report for ${fy}.`);
  };

  const handleUploadAndCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedCompanyId === '' && (!autoIdentifyCompany || !prevFile || !currFile)) {
      setError(
        'Select a company above or enable Auto-Identify Company from PDFs and provide both Previous & Current PDFs.'
      );
      return;
    }
    if ((!prevFile && existingPrevReportId === '') || (!currFile && existingCurrReportId === '')) {
      setError('Provide a PDF (or pick an already-stored report) for both Previous FY and Current FY.');
      return;
    }
    setBusy(true);
    setError(null);
    setDuplicateInfo(null);
    setMessage(null);
    try {
      const prevRes = await uploadOrReuseSlot(selectedCompanyId, prevFY, prevFile, existingPrevReportId);
      const targetCid = selectedCompanyId !== '' ? Number(selectedCompanyId) : prevRes.resolvedCompanyId;
      if (selectedCompanyId === '') {
        handleCompanySelect(String(targetCid));
      }
      const currRes = await uploadOrReuseSlot(targetCid, currFY, currFile, existingCurrReportId);

      const compareJob = await api.compareReportsAsync({
        company_id: targetCid,
        previous_report_id: prevRes.reportId,
        current_report_id: currRes.reportId,
      });
      const analysis = await pollCompareJob(compareJob);
      await onRefresh();
      setActiveJob(null);
      setActiveCompareJob(null);
      setMessage(
        `Completed forensic comparison (#${analysis.id}) for ${analysis.company_name} — Score ${analysis.overall_score.toFixed(1)}/100.`
      );
      onSelectAnalysis(analysis.id);
    } catch (e) {
      if (e instanceof ApiRequestError && e.duplicate) {
        setDuplicateInfo(e.duplicate);
      }
      setError(e instanceof Error ? e.message : 'Upload or comparison failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRetryFailedJob = async () => {
    if (!activeJob) return;
    setBusy(true);
    setError(null);
    try {
      const retried = await api.retryUploadJob(activeJob.id);
      const finished = await pollUploadJob(retried);
      await onRefresh();
      setMessage(
        `Recovered upload job: Report #${finished.report_id} ready under company ID ${finished.company_id}.`
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Retry failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleReassignDuplicate = async () => {
    if (!duplicateInfo || selectedCompanyId === '') return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.reassignReportCompany(
        duplicateInfo.existing_report_id,
        Number(selectedCompanyId)
      );
      await onRefresh();
      setDuplicateInfo(null);
      setMode('existing');
      setMessage(
        `Verified entity text and reassigned Report #${updated.id} (${updated.fiscal_year}) to ${selectedCompany?.name}. You can now compare it below without re-uploading.`
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not reassign report.');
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

      {/* Rich Duplicate PDF Diagnostic Box */}
      {duplicateInfo && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-100">
          <div className="font-semibold uppercase tracking-wider text-amber-300">
            Duplicate PDF Detected (Preserved Existing Record — Not Overwritten)
          </div>
          <div className="mt-1.5 grid grid-cols-1 gap-1 sm:grid-cols-2 text-amber-100/90">
            <span>Report ID: <strong>#{duplicateInfo.existing_report_id}</strong></span>
            <span>Owning Entity: <strong>{duplicateInfo.existing_company_name}</strong></span>
            <span>Fiscal Year: <strong>{duplicateInfo.existing_fiscal_year}</strong></span>
            <span>Filename: <strong>{duplicateInfo.existing_file_name}</strong></span>
          </div>
          <div className="mt-1 font-mono text-[11px] text-amber-200/80">
            SHA-256: {duplicateInfo.existing_file_hash}
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => {
                handleCompanySelect(String(duplicateInfo.existing_company_id));
                setMode('existing');
                setDuplicateInfo(null);
              }}
              className="rounded border border-sky-500/50 bg-sky-500/20 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/30"
            >
              Switch to {duplicateInfo.existing_company_name} &amp; Reuse Report #{duplicateInfo.existing_report_id}
            </button>
            {selectedCompany && selectedCompany.id !== duplicateInfo.existing_company_id && (
              <button
                type="button"
                onClick={handleReassignDuplicate}
                disabled={busy}
                className="rounded border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 text-xs font-medium text-amber-100 hover:bg-amber-500/30"
              >
                Reassign Report #{duplicateInfo.existing_report_id} to {selectedCompany.name}
              </button>
            )}
          </div>
        </div>
      )}

      {/* Main Comparison / Upload & Registration Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="terminal-card p-5 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
            <div>
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
                Forensic Comparison Workspace
              </h2>
              <p className="mt-0.5 text-xs text-slate-400">
                Select a registered legal entity, then reuse stored reports or upload new PDFs.
              </p>
            </div>
            <div className="flex rounded border border-slate-700 bg-slate-950 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setMode('existing')}
                className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium ${
                  mode === 'existing' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <GitCompare className="h-3.5 w-3.5" />
                Reuse Existing ({companyReports.length})
              </button>
              <button
                type="button"
                onClick={() => setMode('upload')}
                className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-medium ${
                  mode === 'upload' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Upload className="h-3.5 w-3.5" />
                Upload PDFs
              </button>
            </div>
          </div>

          {/* Explicit Company Selector */}
          <div className="mt-4">
            <label className="block text-xs font-medium text-slate-300">
              Selected Legal Entity (Same Company Enforced for Both Reports)
            </label>
              <select
                value={selectedCompanyId}
                onChange={(e) => handleCompanySelect(e.target.value)}
                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
              >
                <option value="">-- Select Registered Company (or Auto-Identify via PDF Upload) --</option>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} {c.cin ? `[CIN: ${c.cin}]` : c.bse_code ? `[BSE: ${c.bse_code}]` : ''} ({c.sector})
                  </option>
                ))}
              </select>
              {selectedCompany && (
                <div className="mt-1.5 flex flex-wrap gap-2 text-[11px] text-slate-400">
                  {selectedCompany.cin && (
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-slate-300">
                      CIN: {selectedCompany.cin}
                    </span>
                  )}
                  {selectedCompany.nse_symbol && (
                    <span className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-slate-300">
                      NSE: {selectedCompany.nse_symbol}
                    </span>
                  )}
                  <span className="rounded bg-slate-900 px-1.5 py-0.5 text-sky-300">
                    Sector: {selectedCompany.sector}
                    {selectedCompany.industry_auto_detected
                      ? ` (auto ${(selectedCompany.sector_confidence * 100).toFixed(0)}%)`
                      : ''}
                  </span>
                </div>
              )}
            </div>

          {mode === 'existing' ? (
            <form onSubmit={handleCompareExisting} className="mt-4 space-y-4">
              {selectedCompanyId === '' ? (
                <div className="rounded border border-slate-800 bg-slate-950/60 p-4 text-xs text-slate-400">
                  Choose a company above to view and compare its already-uploaded reports without re-uploading.
                </div>
              ) : companyReports.length < 2 ? (
                <div className="rounded border border-slate-800 bg-slate-950/60 p-4 text-xs text-slate-400">
                  {selectedCompany?.name} currently has {companyReports.length} stored report(s). Switch to{' '}
                  <button
                    type="button"
                    onClick={() => setMode('upload')}
                    className="font-semibold text-sky-400 underline"
                  >
                    Upload PDFs
                  </button>{' '}
                  to upload the remaining financial year(s).
                </div>
              ) : (
                <>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="block text-xs text-slate-400">Previous Financial Year Report</label>
                      <select
                        value={existingPrevReportId}
                        onChange={(e) => setExistingPrevReportId(Number(e.target.value))}
                        className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-100"
                      >
                        {companyReports.map((r) => (
                          <option key={r.id} value={r.id}>
                            #{r.id} · {r.fiscal_year} · {r.file_name} ({r.page_count}p)
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs text-slate-400">Current Financial Year Report</label>
                      <select
                        value={existingCurrReportId}
                        onChange={(e) => setExistingCurrReportId(Number(e.target.value))}
                        className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-100"
                      >
                        {companyReports.map((r) => (
                          <option key={r.id} value={r.id}>
                            #{r.id} · {r.fiscal_year} · {r.file_name} ({r.page_count}p)
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <button
                    type="submit"
                    disabled={busy}
                    className="inline-flex items-center gap-2 rounded bg-sky-600 px-4 py-2 text-xs font-semibold uppercase tracking-wider text-white hover:bg-sky-500 disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    {busy ? 'Comparing Reports...' : 'Compare Selected Stored Reports'}
                  </button>
                  {activeCompareJob && (
                    <div className="rounded border border-slate-700 bg-slate-950/90 p-3 text-xs">
                      <div className="flex items-center justify-between text-slate-200">
                        <span className="font-medium">
                          Forensic Diff Job — {activeCompareJob.stage_message}
                        </span>
                        <span className="mono-num text-sky-400">{activeCompareJob.progress_pct}%</span>
                      </div>
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded bg-slate-800">
                        <div
                          className={`h-full transition-all ${
                            activeCompareJob.status === 'failed' || activeCompareJob.status === 'cancelled'
                              ? 'bg-rose-500'
                              : activeCompareJob.status === 'completed'
                              ? 'bg-emerald-500'
                              : 'bg-sky-500'
                          }`}
                          style={{ width: `${activeCompareJob.progress_pct}%` }}
                        />
                      </div>
                      <div className="mt-2 flex gap-2">
                        {(activeCompareJob.status === 'queued' || activeCompareJob.status === 'processing') && (
                          <button
                            type="button"
                            onClick={() => void handleCancelCompareJob()}
                            className="rounded border border-rose-500/40 bg-rose-500/10 px-2.5 py-1 text-[11px] text-rose-200 hover:bg-rose-500/20"
                          >
                            Cancel Comparison
                          </button>
                        )}
                        {(activeCompareJob.status === 'failed' || activeCompareJob.status === 'cancelled') && (
                          <button
                            type="button"
                            onClick={() => void handleRetryCompareJob()}
                            className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-200 hover:bg-amber-500/20"
                          >
                            <RefreshCw className="h-3 w-3" />
                            Retry Comparison Job
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </>
              )}
            </form>
          ) : (
            <form onSubmit={handleUploadAndCompare} className="mt-4 space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
                  {companyReports.length > 0 && !prevFile && (
                    <div className="mt-2 text-[11px] text-slate-400">
                      Or reuse stored: #{existingPrevReportId || 'none'}
                    </div>
                  )}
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
                  {companyReports.length > 0 && !currFile && (
                    <div className="mt-2 text-[11px] text-slate-400">
                      Or reuse stored: #{existingCurrReportId || 'none'}
                    </div>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs">
                <label className="inline-flex cursor-pointer items-center gap-2 text-slate-300">
                  <input
                    type="checkbox"
                    checked={autoIdentifyCompany}
                    onChange={(e) => setAutoIdentifyCompany(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-900 text-sky-500"
                  />
                  <Sparkles className="h-3.5 w-3.5 text-sky-400" />
                  <span>Auto-identify unseen Legal Entity, CIN, Sector &amp; Accounting Standard from PDF</span>
                </label>
              </div>

              {activeJob && (
                <div className="rounded border border-slate-700 bg-slate-950/90 p-3 text-xs">
                  <div className="flex items-center justify-between text-slate-200">
                    <span className="font-medium">
                      Processing <span className="text-sky-300">{activeJob.file_name}</span> — {activeJob.stage_message}
                    </span>
                    <span className="mono-num text-sky-400">{activeJob.progress_pct}%</span>
                  </div>
                  <div className="mt-2 h-1.5 w-full overflow-hidden rounded bg-slate-800">
                    <div
                      className={`h-full transition-all ${
                        activeJob.status === 'failed'
                          ? 'bg-rose-500'
                          : activeJob.status === 'completed'
                          ? 'bg-emerald-500'
                          : 'bg-sky-500'
                      }`}
                      style={{ width: `${activeJob.progress_pct}%` }}
                    />
                  </div>
                  {activeJob.status === 'failed' && (
                    <button
                      type="button"
                      onClick={() => void handleRetryFailedJob()}
                      className="mt-2 inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-200 hover:bg-amber-500/20"
                    >
                      <RefreshCw className="h-3 w-3" />
                      Retry Async Job
                    </button>
                  )}
                </div>
              )}

              <button
                type="submit"
                disabled={busy || (selectedCompanyId === '' && !autoIdentifyCompany)}
                className="inline-flex items-center gap-2 rounded bg-sky-600 px-4 py-2 text-xs font-semibold uppercase tracking-wider text-white hover:bg-sky-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {busy ? 'Processing PDFs...' : 'Upload & Run Forensic Diff'}
              </button>
            </form>
          )}
        </div>

        {/* Register Company + Seed Demo */}
        <div className="space-y-4">
          <div className="terminal-card p-5">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
              Register Entity
            </h2>
            <form onSubmit={handleCreateCompany} className="mt-3 space-y-2.5">
              <input
                placeholder="Legal Entity Name (e.g., Jet Airways (India) Limited)"
                value={newCompanyName}
                onChange={(e) => setNewCompanyName(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
              />
              <input
                placeholder="Sector (e.g., Commercial Aviation)"
                value={newCompanySector}
                onChange={(e) => setNewCompanySector(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
              />
              <div className="grid grid-cols-2 gap-2">
                <input
                  placeholder="BSE Code (opt.)"
                  value={newBseCode}
                  onChange={(e) => setNewBseCode(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                />
                <input
                  placeholder="NSE Symbol (opt.)"
                  value={newNseSymbol}
                  onChange={(e) => setNewNseSymbol(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold uppercase tracking-wider text-slate-200 hover:bg-slate-700"
              >
                Register &amp; Select Company
              </button>
            </form>
          </div>

          <div className="terminal-card p-5">
            <div className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wider text-slate-200">
              <Database className="h-4 w-4 text-emerald-400" />
              <span>Demonstration Dataset</span>
            </div>
            <p className="mt-1.5 text-xs text-slate-400">
              Generates &amp; ingests clearly labeled sample Indian annual report PDFs (stressed HFC vs. healthy peer).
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

      {/* Stored Reports for Selected Company */}
      {selectedCompany && (
        <div className="terminal-card overflow-hidden">
          <div className="border-b border-slate-800 px-5 py-3">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-200">
              Stored Reports for {selectedCompany.name} ({companyReports.length})
            </h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/70 uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">Report ID</th>
                  <th className="px-3 py-2.5">Fiscal Year</th>
                  <th className="px-3 py-2.5">Filename</th>
                  <th className="px-3 py-2.5">Pages</th>
                  <th className="px-3 py-2.5">Quality</th>
                  <th className="px-3 py-2.5">Scope / Std</th>
                  <th className="px-4 py-2.5">SHA-256 (Prefix)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {companyReports.length === 0 && (
                  <tr>
                    <td colSpan={7} className="px-4 py-4 text-center text-slate-400">
                      No reports stored for this entity yet.
                    </td>
                  </tr>
                )}
                {companyReports.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-800/30">
                    <td className="px-4 py-2 font-mono text-sky-300">#{r.id}</td>
                    <td className="px-3 py-2 text-slate-200">{r.fiscal_year}</td>
                    <td className="px-3 py-2 text-slate-300">{r.file_name}</td>
                    <td className="px-3 py-2 mono-num text-slate-300">{r.page_count}</td>
                    <td className="px-3 py-2 mono-num text-slate-300">
                      {(r.extraction_quality_score * 100).toFixed(0)}%
                    </td>
                    <td className="px-3 py-2 text-slate-400">
                      {r.statement_scope}
                      {r.detected_metadata_json?.accounting_standard
                        ? ` · ${r.detected_metadata_json.accounting_standard}`
                        : ''}
                    </td>
                    <td className="px-4 py-2 font-mono text-slate-400">{r.file_hash.slice(0, 16)}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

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
                    No analyses run yet.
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
