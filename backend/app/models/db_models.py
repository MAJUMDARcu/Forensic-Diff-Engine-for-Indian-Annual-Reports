"""SQLAlchemy ORM models for Forensic Diff Engine."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Company(Base):
    """Corporate entity analyzed by the Forensic Diff Engine."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True, index=True)
    sector: Mapped[str] = mapped_column(String(120), nullable=False, default="Unknown")
    cin: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    bse_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nse_symbol: Mapped[str | None] = mapped_column(String(30), nullable=True)
    industry_auto_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sector_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_historical_case: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    distress_status: Mapped[str] = mapped_column(String(40), default="unknown", nullable=False)
    distress_event_date: Mapped[str | None] = mapped_column(String(30), nullable=True)
    distress_event_type: Mapped[str] = mapped_column(String(60), default="none", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    reports: Mapped[list["AnnualReport"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    analyses: Mapped[list["AnalysisRun"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class AnnualReport(Base):
    """Uploaded annual report PDF and extraction metadata."""

    __tablename__ = "annual_reports"
    __table_args__ = (UniqueConstraint("file_hash", name="uq_report_file_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    fiscal_year: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    filing_date: Mapped[str | None] = mapped_column(String(30), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_scanned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ocr_applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ocr_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    extraction_quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quality_warnings: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    statement_scope: Mapped[str] = mapped_column(String(30), default="consolidated", nullable=False)
    is_demo_sample: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    processing_status: Mapped[str] = mapped_column(String(30), default="ready", nullable=False)
    processing_progress: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    processing_stage: Mapped[str] = mapped_column(String(120), default="completed", nullable=False)
    processing_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    detected_metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    company: Mapped["Company"] = relationship(back_populates="reports")
    sections: Mapped[list["DocumentSection"]] = relationship(
        back_populates="report", cascade="all, delete-orphan"
    )


class DocumentSection(Base):
    """Identified annual report section with page boundaries and extracted content."""

    __tablename__ = "document_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False)
    section_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    start_page: Mapped[int] = mapped_column(Integer, nullable=False)
    end_page: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_quality: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tables_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    report: Mapped["AnnualReport"] = relationship(back_populates="sections")


class AnalysisRun(Base):
    """Year-over-year forensic comparison run."""

    __tablename__ = "analysis_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    previous_report_id: Mapped[int] = mapped_column(
        ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False
    )
    current_report_id: Mapped[int] = mapped_column(
        ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False
    )
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    risk_band: Mapped[str] = mapped_column(String(60), nullable=False)
    extraction_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    financial_data_coverage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    financial_extraction_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    insufficient_evidence_categories: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    sector_profile_used: Mapped[str] = mapped_column(String(60), default="general", nullable=False)
    is_low_quality_warning: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    category_scores_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    section_diffs_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    model_comparison_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    company: Mapped["Company"] = relationship(back_populates="analyses")
    previous_report: Mapped["AnnualReport"] = relationship(foreign_keys=[previous_report_id])
    current_report: Mapped["AnnualReport"] = relationship(foreign_keys=[current_report_id])
    flags: Mapped[list["ForensicFlag"]] = relationship(
        back_populates="analysis_run", cascade="all, delete-orphan"
    )
    metrics: Mapped[list["FinancialMetric"]] = relationship(
        back_populates="analysis_run", cascade="all, delete-orphan"
    )
    line_items: Mapped[list["FinancialLineItem"]] = relationship(
        back_populates="analysis_run", cascade="all, delete-orphan"
    )


class ForensicFlag(Base):
    """Evidence-backed forensic warning signal."""

    __tablename__ = "forensic_flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    analysis_run_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="moderate")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    previous_observation: Mapped[str] = mapped_column(Text, nullable=False)
    current_observation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_snippet: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    previous_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_name: Mapped[str] = mapped_column(String(120), nullable=False, default="General")
    change_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    score_contribution: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score_reason: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    alternative_explanations_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    financial_relevance: Mapped[str] = mapped_column(Text, default="", nullable=False)
    recommended_verification: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_extraction_warning: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    analysis_run: Mapped["AnalysisRun"] = relationship(back_populates="flags")


class FinancialLineItem(Base):
    """Full provenance record for every extracted financial statement line item."""

    __tablename__ = "financial_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    analysis_run_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_name: Mapped[str] = mapped_column(String(200), nullable=False)
    fiscal_year: Mapped[str] = mapped_column(String(30), nullable=False)
    statement_type: Mapped[str] = mapped_column(String(60), nullable=False)
    reporting_basis: Mapped[str] = mapped_column(String(40), nullable=False)
    original_label: Mapped[str] = mapped_column(String(255), nullable=False)
    canonical_field: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    original_amount: Mapped[float] = mapped_column(Float, nullable=False)
    original_unit: Mapped[str] = mapped_column(String(40), nullable=False)
    normalized_amount_crores: Mapped[float] = mapped_column(Float, nullable=False)
    pdf_page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    table_row_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    table_col_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column_header: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    extraction_method: Mapped[str] = mapped_column(String(60), nullable=False)
    extraction_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    raw_ocr_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    bbox_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    alternative_candidates_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    validation_checks_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    analyst_adjusted_amount_crores: Mapped[float | None] = mapped_column(Float, nullable=True)
    analyst_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    analyst_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    correction_history_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    analysis_run: Mapped["AnalysisRun"] = relationship(back_populates="line_items")


class FinancialMetric(Base):
    """Calculated financial ratio and year-over-year delta with explicit status and provenance."""

    __tablename__ = "financial_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    analysis_run_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    metric_name: Mapped[str] = mapped_column(String(120), nullable=False)
    previous_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    abs_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    pct_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(30), nullable=False, default="ratio")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="missing_data")
    status_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    formula_description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    previous_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    current_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    provenance_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_deterioration: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")

    analysis_run: Mapped["AnalysisRun"] = relationship(back_populates="metrics")


class UploadJob(Base):
    """Asynchronous PDF upload & extraction job with progress and retry support."""

    __tablename__ = "upload_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("annual_reports.id", ondelete="SET NULL"), nullable=True)
    fiscal_year: Mapped[str] = mapped_column(String(30), nullable=False)
    filing_date: Mapped[str | None] = mapped_column(String(30), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="queued", nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stage_message: Mapped[str] = mapped_column(String(255), default="Queued for processing", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    auto_create_company: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PageExtractionCache(Base):
    """Content-addressed page extraction cache keyed by (file_hash, page_number, provider_name)."""

    __tablename__ = "page_extraction_cache"
    __table_args__ = (UniqueConstraint("file_hash", "page_number", "provider_name", name="uq_page_cache_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_name: Mapped[str] = mapped_column(String(80), nullable=False)
    text_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    word_boxes_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    tables_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class KnowledgeRegistryEntry(Base):
    """Persistent, versioned, rollback-capable knowledge registry for learned terminology/layouts/units."""

    __tablename__ = "knowledge_registry_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    entry_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    pattern_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    target_value: Mapped[str] = mapped_column(String(255), nullable=False)
    statement_type: Mapped[str] = mapped_column(String(60), default="balance_sheet", nullable=False)
    sector_key: Mapped[str] = mapped_column(String(60), default="general", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    parent_version_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="human_verified", nullable=False)
    provenance_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ComparisonJob(Base):
    """Asynchronous comparison & extraction-recovery job tracker with checkpointing & cancellation."""

    __tablename__ = "comparison_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    previous_report_id: Mapped[int] = mapped_column(ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False)
    current_report_id: Mapped[int] = mapped_column(ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False)
    analysis_run_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stage_message: Mapped[str] = mapped_column(String(255), default="Queued for comparison", nullable=False)
    recovery_events_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
