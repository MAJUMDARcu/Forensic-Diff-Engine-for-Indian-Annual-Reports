export interface Company {
  id: number;
  name: string;
  sector: string;
  cin: string | null;
  bse_code: string | null;
  nse_symbol: string | null;
  industry_auto_detected: boolean;
  sector_confidence: number;
  is_historical_case: boolean;
  distress_status: string;
  distress_event_date: string | null;
  distress_event_type: string;
  notes: string | null;
  created_at: string;
}

export interface DetectedReportMetadata {
  legal_name?: string | null;
  cin?: string | null;
  bse_code?: string | null;
  nse_symbol?: string | null;
  isin?: string | null;
  detected_fiscal_year?: string | null;
  detected_sector_key?: string;
  detected_sector_display?: string;
  sector_confidence?: number;
  requires_manual_sector_confirmation?: boolean;
  reporting_basis?: string;
  accounting_standard?: string;
  reporting_unit?: string;
  evidence_snippets?: string[];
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
  processing_status: string;
  processing_progress: number;
  processing_stage: string;
  processing_error: string;
  detected_metadata_json: DetectedReportMetadata;
  created_at: string;
}

export interface UploadJob {
  id: string;
  company_id: number | null;
  report_id: number | null;
  fiscal_year: string;
  file_name: string;
  status: 'queued' | 'processing' | 'completed' | 'failed' | string;
  progress_pct: number;
  stage_message: string;
  error_message: string;
  auto_create_company: boolean;
  created_at: string;
  updated_at: string;
}

export interface ComparisonJob {
  id: string;
  company_id: number;
  previous_report_id: number;
  current_report_id: number;
  status: 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled' | string;
  progress_pct: number;
  stage_message: string;
  recovery_events_json: Array<Record<string, unknown>>;
  cancel_requested: boolean;
  error_message: string;
  analysis_run_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeRegistryEntry {
  id: number;
  entry_type: string;
  pattern_key: string;
  target_value: string;
  statement_type: string;
  sector_key: string;
  version: number;
  is_active: boolean;
  parent_version_id: number | null;
  source: string;
  provenance_note: string;
  created_at: string;
}

export interface SectorProfile {
  sector_key: string;
  display_name: string;
  regulatory_framework: string;
  key_warning_indicators: string[];
  caveats: string[];
  requires_manual_confirmation: boolean;
  healthy_current_ratio_floor: number;
  debt_to_equity_concern_threshold: number;
  interest_coverage_concern_threshold: number;
  receivables_deterioration_pct: number;
  applicability: Record<string, boolean>;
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
  financial_relevance?: string;
  recommended_verification?: string;
  is_extraction_warning: boolean;
}

export interface FinancialLineItem {
  id: number;
  company_name: string;
  fiscal_year: string;
  statement_type: string;
  reporting_basis: string;
  original_label: string;
  canonical_field: string;
  original_amount: number;
  original_unit: string;
  normalized_amount_crores: number;
  pdf_page_number: number;
  table_row_index: number | null;
  table_col_index: number | null;
  column_header: string;
  extraction_method: string;
  extraction_confidence: number;
  raw_ocr_text?: string;
  bbox_json?: number[] | null;
  alternative_candidates_json?: Array<{
    method?: string;
    raw_text?: string;
    normalized_crores?: number;
    confidence?: number;
    supported_by_identity?: boolean;
    edge_clip_warning?: boolean;
  }>;
  validation_checks_json?: Array<{
    check?: string;
    passed?: boolean;
    expected?: number | null;
    observed?: number | null;
    diff?: number | null;
    detail?: string;
  }>;
  analyst_adjusted_amount_crores?: number | null;
  analyst_note?: string;
  analyst_updated_at?: string | null;
  correction_history_json?: Array<{
    timestamp: string;
    original_normalized_crores: number;
    previous_adjusted_crores?: number | null;
    new_adjusted_amount_crores: number;
    analyst_note: string;
  }>;
}

export interface FinancialMetric {
  id: number;
  metric_name: string;
  previous_value: number | null;
  current_value: number | null;
  abs_change: number | null;
  pct_change: number | null;
  unit: string;
  status: string;
  status_reason: string;
  formula_description: string;
  previous_confidence: number;
  current_confidence: number;
  provenance_json: Record<string, unknown>;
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
  financial_data_coverage: number;
  financial_extraction_confidence: number;
  insufficient_evidence_categories: string[];
  sector_profile_used: string;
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
    risk_dimensions?: Record<string, number>;
    nlp_details?: Record<string, unknown>;
    ml_details?: {
      sector_display_name?: string;
      sector_regulatory_framework?: string;
      sector_requires_confirmation?: boolean;
      sector_warning_indicators?: string[];
      sector_caveats?: string[];
      table_confidences_prev?: Record<string, number>;
      table_confidences_curr?: Record<string, number>;
      [key: string]: unknown;
    };
  };
  summary: string;
  flags: ForensicFlag[];
  metrics: FinancialMetric[];
  line_items?: FinancialLineItem[];
}

export interface DuplicateReportDetail {
  code: 'DUPLICATE_PDF';
  message: string;
  existing_report_id: number;
  existing_company_id: number;
  existing_company_name: string;
  existing_fiscal_year: string;
  existing_file_name: string;
  existing_file_hash: string;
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
  detection_window?: string;
  comparison_pair: string;
  publication_date: string;
  event_date: string | null;
  lead_time_months: number | null;
  peer_group: string;
  data_source: string;
  extraction_coverage?: number | null;
  processing_latency_ms?: number;
  category_scores: Record<string, number>;
  rule_based_score: number;
  nlp_based_score: number;
  ml_anomaly_score: number;
  combined_score: number;
  flagged_at_40: boolean;
  notes: string;
}

export interface AuthenticBacktestCase {
  analysis_id: number;
  company: string;
  sector: string;
  comparison_pair: string;
  event_date: string | null;
  detection_window: string;
  data_source: string;
  overall_score: number;
  risk_band: string;
  financial_data_coverage: number;
  financial_extraction_confidence: number;
  extraction_accuracy: number | null;
  ratio_calculation_accuracy: number | null;
  ground_truth_checks: Array<{
    metric: string;
    expected: number;
    observed: number | null;
    passed: boolean;
  }>;
  notes: string;
}

export interface SyntheticBacktestCase {
  analysis_id: number;
  company: string;
  sector: string;
  comparison_pair: string;
  overall_score: number;
  risk_band: string;
  financial_data_coverage: number;
  financial_extraction_confidence: number;
  data_source: string;
  detection_window: string;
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
  authentic_pdf_count?: number;
  excerpt_benchmark_count?: number;
  average_lead_time_months: number | null;
  processing_latency_ms?: number;
  validation_protocol: string;
  statistical_caveat: string;
  cases: BacktestCaseResult[];
  authentic_real_world_cases?: AuthenticBacktestCase[];
  synthetic_demo_cases?: SyntheticBacktestCase[];
  extraction_benchmark_summary?: {
    authentic_runs_count: number;
    synthetic_runs_count: number;
    avg_authentic_coverage: number | null;
    verified_ratio_accuracy: number | null;
    verified_extraction_accuracy: number | null;
  };
  model_ablation: Record<string, AblationMetrics>;
  false_positives: BacktestCaseResult[];
  false_negatives: BacktestCaseResult[];
}
