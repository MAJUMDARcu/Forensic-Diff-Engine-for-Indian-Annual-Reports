import type {
  AnalysisDetail,
  AnalysisSummary,
  AnnualReport,
  BacktestReport,
  Company,
  DashboardStats,
} from '../types/api';

const API_BASE = '/api/v1';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) msg = String(err.detail);
    } catch {
      // ignore non-json
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getDashboard: () => request<DashboardStats>('/dashboard'),
  listCompanies: () => request<Company[]>('/companies'),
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
  listAnalyses: () => request<AnalysisSummary[]>('/analyses'),
  getAnalysis: (id: number) => request<AnalysisDetail>(`/analyses/${id}`),
  seedDemo: () => request<{ status: string; analysis_run_ids: number[] }>('/demo/seed', { method: 'POST' }),
  runBacktest: () => request<BacktestReport>('/backtesting/run'),
};
