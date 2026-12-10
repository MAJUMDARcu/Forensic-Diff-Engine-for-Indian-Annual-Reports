import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  FileDiff,
  History,
  LayoutDashboard,
  SearchCheck,
} from 'lucide-react';
import type { AnalysisDetail, AnalysisSummary, AnnualReport, Company, DashboardStats } from './types/api';
import { api } from './services/api';
import { DashboardPage } from './pages/DashboardPage';
import { CompanyAnalysisPage } from './pages/CompanyAnalysisPage';
import { ForensicComparisonPage } from './pages/ForensicComparisonPage';
import { EvidenceViewerPage } from './pages/EvidenceViewerPage';
import { BacktestingPage } from './pages/BacktestingPage';

type TabKey = 'dashboard' | 'analysis' | 'comparison' | 'evidence' | 'backtesting';

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('dashboard');
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [reports, setReports] = useState<AnnualReport[]>([]);
  const [analyses, setAnalyses] = useState<AnalysisSummary[]>([]);
  const [selectedAnalysis, setSelectedAnalysis] = useState<AnalysisDetail | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      setApiError(null);
      const [dash, comps, reps, runs] = await Promise.all([
        api.getDashboard(),
        api.listCompanies(),
        api.listReports(),
        api.listAnalyses(),
      ]);
      setStats(dash);
      setCompanies(comps);
      setReports(reps);
      setAnalyses(runs);
    } catch (e) {
      setApiError(e instanceof Error ? e.message : 'Unable to reach FastAPI backend.');
    }
  }, []);

  const handleSelectAnalysis = useCallback(async (id: number) => {
    try {
      const detail = await api.getAnalysis(id);
      setSelectedAnalysis(detail);
      setActiveTab('analysis');
    } catch (e) {
      setApiError(e instanceof Error ? e.message : 'Failed to load analysis details.');
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const navItems: { key: TabKey; label: string; icon: typeof LayoutDashboard }[] = [
    { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { key: 'analysis', label: 'Company Analysis', icon: BarChart3 },
    { key: 'comparison', label: 'Forensic Comparison', icon: FileDiff },
    { key: 'evidence', label: 'Evidence Viewer', icon: SearchCheck },
    { key: 'backtesting', label: 'Backtesting Lab', icon: History },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Research Terminal Header */}
      <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-3 px-4 py-3 sm:flex-row sm:items-center sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-md border border-sky-500/40 bg-sky-500/15 text-sky-400">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-wide text-white">
                FORENSIC DIFF ENGINE
              </div>
              <div className="text-[11px] text-slate-400">
                Early Warning Signals in Indian Corporate Annual Reports (Ind AS / SEBI / SA)
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {selectedAnalysis && (
              <div className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-300">
                Active: <strong className="text-white">{selectedAnalysis.company_name}</strong> (
                {selectedAnalysis.previous_fiscal_year} → {selectedAnalysis.current_fiscal_year})
              </div>
            )}
          </div>
        </div>

        {/* Navigation Bar */}
        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 sm:px-6">
          {navItems.map(({ key, label, icon: Icon }) => {
            const active = activeTab === key;
            return (
              <button
                key={key}
                onClick={() => setActiveTab(key)}
                className={`inline-flex items-center gap-2 border-b-2 px-3.5 py-2.5 text-xs font-medium whitespace-nowrap transition ${
                  active
                    ? 'border-sky-400 text-sky-300'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            );
          })}
        </nav>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {apiError && (
          <div className="mb-4 rounded border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
            Backend connection note: {apiError}
          </div>
        )}

        {activeTab === 'dashboard' && (
          <DashboardPage
            stats={stats}
            companies={companies}
            reports={reports}
            onRefresh={refreshAll}
            onSelectAnalysis={handleSelectAnalysis}
          />
        )}
        {activeTab === 'analysis' && (
          <CompanyAnalysisPage
            analysis={selectedAnalysis}
            companies={companies}
            allAnalyses={analyses}
            onRefresh={refreshAll}
            onSelectAnalysis={handleSelectAnalysis}
          />
        )}
        {activeTab === 'comparison' && (
          <ForensicComparisonPage
            analysis={selectedAnalysis}
            onAnalysisUpdated={(updated) => setSelectedAnalysis(updated)}
          />
        )}
        {activeTab === 'evidence' && <EvidenceViewerPage analysis={selectedAnalysis} />}
        {activeTab === 'backtesting' && <BacktestingPage />}
      </main>
    </div>
  );
}
