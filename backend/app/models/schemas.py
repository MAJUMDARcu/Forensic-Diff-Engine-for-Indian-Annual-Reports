"""Pydantic API schemas for requests and responses."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    sector: str = Field(default="Unknown", max_length=120)
    cin: str | None = Field(default=None, max_length=30)
    bse_code: str | None = Field(default=None, max_length=20)
    nse_symbol: str | None = Field(default=None, max_length=30)
    industry_auto_detected: bool = False
    sector_confidence: float = 0.0
    is_historical_case: bool = False
    distress_status: str = "unknown"
    distress_event_date: str | None = None
    distress_event_type: str = "none"
    notes: str | None = None


class CompanySectorUpdate(BaseModel):
    sector: str = Field(..., min_length=2, max_length=120)
    cin: str | None = Field(default=None, max_length=30)
    bse_code: str | None = Field(default=None, max_length=20)
    nse_symbol: str | None = Field(default=None, max_length=30)


class CompanyOut(CompanyCreate):
    id: int
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class DocumentSectionOut(BaseModel):
    id: int
    section_type: str
    title: str
    start_page: int
    end_page: int
    extraction_quality: float
    word_count: int
    text_content: str
    tables_json: list
    model_config = ConfigDict(from_attributes=True)


class AnnualReportOut(BaseModel):
    id: int
    company_id: int
    fiscal_year: str
    filing_date: str | None
    file_name: str
    file_hash: str
    file_size_bytes: int
    page_count: int
    is_scanned: bool
    ocr_applied: bool
    ocr_available: bool
    extraction_quality_score: float
    quality_warnings: list
    statement_scope: str
    is_demo_sample: bool
    processing_status: str = "ready"
    processing_progress: int = 100
    processing_stage: str = "completed"
    processing_error: str = ""
    detected_metadata_json: dict = {}
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AnnualReportDetailOut(AnnualReportOut):
    sections: list[DocumentSectionOut] = []


class ForensicFlagOut(BaseModel):
    id: int
    category: str
    severity: str
    title: str
    previous_observation: str
    current_observation: str
    evidence_snippet: str
    page_number: int | None
    previous_page_number: int | None
    section_name: str
    change_explanation: str
    score_contribution: float
    score_reason: str
    confidence_level: str
    alternative_explanations_json: list[str]
    financial_relevance: str = ""
    recommended_verification: str = ""
    is_extraction_warning: bool
    model_config = ConfigDict(from_attributes=True)


class UploadJobOut(BaseModel):
    id: int
    company_id: int | None
    report_id: int | None
    fiscal_year: str
    filing_date: str | None
    file_name: str
    file_hash: str
    file_size_bytes: int
    status: str
    progress_pct: int
    stage_message: str
    error_message: str
    auto_create_company: bool
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class FinancialLineItemOut(BaseModel):
    id: int
    company_name: str
    fiscal_year: str
    statement_type: str
    reporting_basis: str
    original_label: str
    canonical_field: str
    original_amount: float
    original_unit: str
    normalized_amount_crores: float
    pdf_page_number: int
    table_row_index: int | None
    table_col_index: int | None
    column_header: str
    extraction_method: str
    extraction_confidence: float
    raw_ocr_text: str = ""
    bbox_json: list[float] | None = None
    alternative_candidates_json: list[dict] = []
    validation_checks_json: list[dict] = []
    analyst_adjusted_amount_crores: float | None = None
    analyst_note: str = ""
    analyst_updated_at: datetime | None = None
    correction_history_json: list[dict] = []
    model_config = ConfigDict(from_attributes=True)


class LineItemCorrectionRequest(BaseModel):
    adjusted_amount_crores: float
    analyst_note: str
    corrected_unit: str | None = None
    corrected_canonical_field: str | None = None
    corrected_reporting_scope: str | None = None
    save_to_knowledge_registry: bool = False


class KnowledgeRegistryEntryCreate(BaseModel):
    entry_type: str = Field(default="terminology_mapping", max_length=50)
    pattern_key: str = Field(..., min_length=2, max_length=255)
    target_value: str = Field(..., min_length=2, max_length=255)
    statement_type: str = Field(default="balance_sheet", max_length=60)
    sector_key: str = Field(default="general", max_length=60)
    source: str = Field(default="human_verified", max_length=40)
    provenance_note: str = ""


class KnowledgeRegistryEntryOut(BaseModel):
    id: int
    entry_type: str
    pattern_key: str
    target_value: str
    statement_type: str
    sector_key: str
    version: int
    is_active: bool
    parent_version_id: int | None
    source: str
    provenance_note: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ComparisonJobOut(BaseModel):
    id: int
    company_id: int
    previous_report_id: int
    current_report_id: int
    analysis_run_id: int | None
    status: str
    progress_pct: int
    stage_message: str
    recovery_events_json: list = []
    cancel_requested: bool
    error_message: str
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class FinancialMetricOut(BaseModel):
    id: int
    metric_name: str
    previous_value: float | None
    current_value: float | None
    abs_change: float | None
    pct_change: float | None
    unit: str
    status: str
    status_reason: str
    formula_description: str
    previous_confidence: float
    current_confidence: float
    provenance_json: dict
    is_deterioration: bool
    explanation: str
    model_config = ConfigDict(from_attributes=True)


class ReportCompanyReassign(BaseModel):
    company_id: int


class CompareRequest(BaseModel):
    company_id: int
    previous_report_id: int
    current_report_id: int


class AnalysisRunSummaryOut(BaseModel):
    id: int
    company_id: int
    company_name: str
    previous_report_id: int
    current_report_id: int
    previous_fiscal_year: str
    current_fiscal_year: str
    overall_score: float
    risk_band: str
    extraction_confidence: float
    financial_data_coverage: float
    financial_extraction_confidence: float
    insufficient_evidence_categories: list[str]
    sector_profile_used: str
    is_low_quality_warning: bool
    category_scores_json: dict
    flag_count: int
    high_risk_flag_count: int
    created_at: datetime


class AnalysisRunDetailOut(AnalysisRunSummaryOut):
    section_diffs_json: list
    model_comparison_json: dict
    summary: str
    flags: list[ForensicFlagOut]
    metrics: list[FinancialMetricOut]
    line_items: list[FinancialLineItemOut] = []


class DashboardStatsOut(BaseModel):
    total_companies: int
    total_reports: int
    total_analyses: int
    high_risk_flags: int
    moderate_risk_flags: int
    recent_analyses: list[AnalysisRunSummaryOut]
