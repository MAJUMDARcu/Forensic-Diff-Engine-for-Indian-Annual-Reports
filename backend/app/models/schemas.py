"""Pydantic API schemas for requests and responses."""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    sector: str = Field(default="Unknown", max_length=120)
    bse_code: str | None = Field(default=None, max_length=20)
    nse_symbol: str | None = Field(default=None, max_length=30)
    is_historical_case: bool = False
    distress_status: str = "unknown"
    distress_event_date: str | None = None
    distress_event_type: str = "none"
    notes: str | None = None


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
    is_extraction_warning: bool
    model_config = ConfigDict(from_attributes=True)


class FinancialMetricOut(BaseModel):
    id: int
    metric_name: str
    previous_value: float | None
    current_value: float | None
    abs_change: float | None
    pct_change: float | None
    unit: str
    is_deterioration: bool
    explanation: str
    model_config = ConfigDict(from_attributes=True)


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


class DashboardStatsOut(BaseModel):
    total_companies: int
    total_reports: int
    total_analyses: int
    high_risk_flags: int
    moderate_risk_flags: int
    recent_analyses: list[AnalysisRunSummaryOut]
