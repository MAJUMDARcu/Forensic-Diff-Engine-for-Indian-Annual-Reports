import type {
  AnalysisDetail,
  AnalysisSummary,
  AnnualReport,
  BacktestReport,
  Company,
  ComparisonJob,
  DashboardStats,
  DuplicateReportDetail,
  FinancialLineItem,
  KnowledgeRegistryEntry,
  SectorProfile,
  UploadJob,
} from '../types/api';

const API_BASE = '/api/v1';

export class ApiRequestError extends Error {
  status: number;
  duplicate?: DuplicateReportDetail;

  constructor(message: string, status: number, duplicate?: DuplicateReportDetail) {
    super(message);
    this.status = status;
    this.duplicate = duplicate;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch (networkErr) {
    const reason = networkErr instanceof Error ? networkErr.message : 'Network connection aborted';
    throw new ApiRequestError(
      `Unable to reach Forensic Engine API (${reason}). Verify backend server status on port 8000.`,
      0
    );
  }
  if (!res.ok) {
    let msg = `Forensic API error (${res.status})`;
    let dup: DuplicateReportDetail | undefined;
    try {
      const rawText = await res.text();
      if (rawText) {
        try {
          const err = JSON.parse(rawText);
          if (err?.detail && typeof err.detail === 'object' && err.detail.code === 'DUPLICATE_PDF') {
            dup = err.detail as DuplicateReportDetail;
            msg = dup.message;
          } else if (err?.detail) {
            msg = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
          } else {
            msg = rawText.slice(0, 300);
          }
        } catch {
          const cleaned = rawText.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
          msg =
            res.status >= 500
              ? `Server or proxy error (${res.status}): ${cleaned || 'Request exceeded timeout or backend threw an unexpected error. No partial analysis was saved.'}`
              : `${msg}: ${cleaned.slice(0, 260)}`;
        }
      } else if (res.status >= 500) {
        msg = `Server or upstream proxy timeout (${res.status}) while processing large annual reports. Check backend logs or retry on stored reports.`;
      }
    } catch {
      if (res.status >= 500) {
        msg = `Server error (${res.status}): Unable to read response body. Check backend logs.`;
      }
    }
    throw new ApiRequestError(msg, res.status, dup);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getDashboard: () => request<DashboardStats>('/dashboard'),
  listCompanies: () => request<Company[]>('/companies'),
  listSectors: () => request<SectorProfile[]>('/sectors'),
  updateCompanySector: (
    companyId: number,
    payload: { sector: string; cin?: string; bse_code?: string; nse_symbol?: string }
  ) =>
    request<Company>(`/companies/${companyId}/sector`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  createCompany: (payload: {
    name: string;
    sector: string;
    bse_code?: string;
    nse_symbol?: string;
  }) =>
    request<Company>('/companies', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  listReports: (companyId?: number) =>
    request<AnnualReport[]>(companyId ? `/reports?company_id=${companyId}` : '/reports'),
  uploadReport: (formData: FormData) =>
    request<AnnualReport>('/reports/upload', {
      method: 'POST',
      body: formData,
    }),
  uploadReportAsync: (formData: FormData) =>
    request<UploadJob>('/reports/upload-async', {
      method: 'POST',
      body: formData,
    }),
  getUploadJob: (jobId: string) => request<UploadJob>(`/upload-jobs/${jobId}`),
  retryUploadJob: (jobId: string) =>
    request<UploadJob>(`/upload-jobs/${jobId}/retry`, { method: 'POST' }),
  getAnalysisExportUrl: (analysisId: number, format: 'json' | 'markdown' | 'html') =>
    `${API_BASE}/analyses/${analysisId}/export?format=${format}`,
  reassignReportCompany: (reportId: number, companyId: number) =>
    request<AnnualReport>(`/reports/${reportId}/company`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ company_id: companyId }),
    }),
  compareReports: (payload: {
    company_id: number;
    previous_report_id: number;
    current_report_id: number;
  }) =>
    request<AnalysisDetail>('/analyses/compare', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  compareReportsAsync: (payload: {
    company_id: number;
    previous_report_id: number;
    current_report_id: number;
  }) =>
    request<ComparisonJob>('/analyses/compare-async', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  getCompareJob: (jobId: string) => request<ComparisonJob>(`/compare-jobs/${jobId}`),
  cancelCompareJob: (jobId: string) =>
    request<ComparisonJob>(`/compare-jobs/${jobId}/cancel`, { method: 'POST' }),
  retryCompareJob: (jobId: string) =>
    request<ComparisonJob>(`/compare-jobs/${jobId}/retry`, { method: 'POST' }),
  listAnalyses: () => request<AnalysisSummary[]>('/analyses'),
  getAnalysis: (id: number) => request<AnalysisDetail>(`/analyses/${id}`),
  recalculateAnalysis: (analysisId: number) =>
    request<AnalysisDetail>(`/analyses/${analysisId}/recalculate`, { method: 'POST' }),
  correctLineItem: (
    itemId: number,
    payload: {
      adjusted_amount_crores: number;
      analyst_note: string;
      corrected_unit?: string;
      corrected_canonical_field?: string;
      corrected_reporting_scope?: string;
      save_to_knowledge_registry?: boolean;
    }
  ) =>
    request<FinancialLineItem>(`/line-items/${itemId}/correct`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  listKnowledge: (activeOnly = true) =>
    request<KnowledgeRegistryEntry[]>(`/knowledge?active_only=${activeOnly ? 'true' : 'false'}`),
  rollbackKnowledge: (entryId: number) =>
    request<KnowledgeRegistryEntry>(`/knowledge/${entryId}/rollback`, { method: 'POST' }),
  seedDemo: () => request<{ status: string; analysis_run_ids: number[] }>('/demo/seed', { method: 'POST' }),
  runBacktest: () => request<BacktestReport>('/backtesting/run'),
};
