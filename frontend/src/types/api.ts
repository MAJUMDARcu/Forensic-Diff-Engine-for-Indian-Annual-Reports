export interface Company {
  id: number;
  name: string;
  sector: string;
  bse_code: string | null;
  nse_symbol: string | null;
  is_historical_case: boolean;
  distress_status: string;
  distress_event_date: string | null;
  distress_event_type: string;
  notes: string | null;
  created_at: string;
}

export interface AnnualReport {
  id: number;
  company_id: number;
  fiscal_year: string;
  filing_date: string | null;
  file_name: string;
  file_hash: string;
  file_size_bytes: number;
  page_count: number;
  is_scanned: boolean;
  ocr_applied: boolean;
  ocr_available: boolean;
  extraction_quality_score: number;
  quality_warnings: string[];
  statement_scope: string;
  is_demo_sample: boolean;
  created_at: string;
}

export interface ForensicFlag {
  id: number;
  category: string;
  severity: 'low' | 'moderate' | 'high' | 'critical' | string;
  title: string;
  previous_observation: string;
  current_observation: string;
  evidence_snippet: string;
  page_number: number | null;
  previous_page_number: number | null;
  section_name: string;
  change_explanation: string;
  score_contribution: number;
  score_reason: string;
  confidence_level: string;
  alternative_explanations_json: string[];
  is_extraction_warning: boolean;
}

export interface FinancialMetric {
  id: number;
  metric_name: string;
  previous_value: number | null;
  current_value: number | null;
  abs_change: number | null;
  pct_change: number | null;
  unit: string;
  is_deterioration: boolean;
  explanation: string;
}

export interface SectionDiff {
  section_type: string;
  title: string;
  previous_pages: string;
  current_pages: string;
  similarity_ratio: number;
  extraction_reliable: boolean;
  note: string;
  added_sentences: { page: number; text: string }[];
  removed_sentences: { page: number; text: string }[];
}

export interface AnalysisSummary {
  id: number;
  company_id: number;
  company_name: string;
  previous_report_id: number;
  current_report_id: number;
  previous_fiscal_year: string;
  current_fiscal_year: string;
  overall_score: number;
  risk_band: string;
  extraction_confidence: number;
  is_low_quality_warning: boolean;
  category_scores_json: Record<string, number>;
  flag_count: number;
  high_risk_flag_count: number;
  created_at: string;
}

export interface AnalysisDetail extends AnalysisSummary {
  section_diffs_json: SectionDiff[];
  model_comparison_json: {
    rule_based_score: number;
    nlp_based_score: number;
    ml_anomaly_score: number;
    combined_score: number;
    nlp_details?: Record<string, unknown>;
    ml_details?: Record<string, unknown>;
  };
  summary: string;
  flags: ForensicFlag[];
  metrics: FinancialMetric[];
}

export interface DashboardStats {
  total_companies: number;
  total_reports: number;
  total_analyses: number;
  high_risk_flags: number;
  moderate_risk_flags: number;
  recent_analyses: AnalysisSummary[];
}

export interface BacktestCaseResult {
  company: string;
  sector: string;
  is_distressed: boolean;
  distress_category: string;
  comparison_pair: string;
  publication_date: string;
  event_date: string | null;
  lead_time_months: number | null;
  peer_group: string;
  data_source: string;
  category_scores: Record<string, number>;
  rule_based_score: number;
  nlp_based_score: number;
  ml_anomaly_score: number;
  combined_score: number;
  flagged_at_40: boolean;
  notes: string;
}

export interface AblationMetrics {
  threshold: number;
  precision: number;
  recall: number;
  f1_score: number;
  false_positive_rate: number;
  false_negative_rate: number;
  roc_auc: number | null;
  confusion_matrix: { tp: number; fp: number; fn: number; tn: number };
}

export interface BacktestReport {
  sample_size: number;
  distressed_count: number;
  healthy_peer_count: number;
  average_lead_time_months: number | null;
  validation_protocol: string;
  statistical_caveat: string;
  cases: BacktestCaseResult[];
  model_ablation: Record<string, AblationMetrics>;
  false_positives: BacktestCaseResult[];
  false_negatives: BacktestCaseResult[];
}
